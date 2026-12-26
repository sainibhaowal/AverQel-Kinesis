from __future__ import annotations

from .shared import (
    _ANY_AGENT,
    UTC,
    Any,
    Path,
    ShellKind,
    TerminalBackendSession,
    TerminalJobList,
    asyncio,
    contextlib,
    dataclass,
    datetime,
    replace,
    uuid,
)  # noqa: F401  # noqa: F401  # noqa: F401


@dataclass(slots=True)
class TerminalSession:
    """One live terminal session."""

    #: The session's opaque identifier.
    id: str
    #: The tenant that owns the session.
    tenant_id: uuid.UUID
    #: The user that owns the session.
    user_id: uuid.UUID
    #: The conversation that owns the session.
    conversation_id: uuid.UUID
    #: The shell kind the session runs.
    shell: ShellKind
    #: The directory the session runs in.
    cwd: Path
    #: The child process the session drives.
    process: TerminalBackendSession
    #: The wall-clock time the session was opened.
    created_at: datetime
    #: The wall-clock time of the session's last use.
    last_used_at: datetime
    #: Whether the child runs behind a pseudo-terminal.
    pty: bool
    #: The exact agent that opened the session; None identifies the root agent.
    agent_id: uuid.UUID | None = None
    #: The effective permission mode the session was sandboxed with at creation.
    permission_mode: str = "workspace-write"
    #: Readiness/activity state: idle | busy | unknown.
    activity_state: str = "unknown"
    #: Monotonic revision for activity observations.
    activity_revision: int = 0
    #: Whether the controlled prompt marker has been seen.
    prompt_seen: bool = False
    #: Timestamp of last output.
    last_output_at: float = 0.0

    def owned_by(
        self,
        *,
        tenant_id: uuid.UUID,
        user_id: uuid.UUID,
        conversation_id: uuid.UUID,
        agent_id: uuid.UUID | None | object = _ANY_AGENT,
    ) -> bool:
        """Report whether one caller owns the session.

        Args:
            tenant_id: The calling tenant.
            user_id: The calling user.
            conversation_id: The calling conversation.

        Returns:
            True when the session belongs to the caller.
        """
        return (
            self.tenant_id == tenant_id
            and self.user_id == user_id
            and self.conversation_id == conversation_id
            and (agent_id is _ANY_AGENT or self.agent_id == agent_id)
        )

    def idle_seconds(self) -> float:
        """Return the time since the session was last used.

        Returns:
            The idle time in seconds.
        """
        return max(0.0, (datetime.now(UTC) - self.last_used_at).total_seconds())

    def inspect_activity(self) -> dict[str, Any]:
        """Observe command activity without interpreting output.

        Returns:
            A dict with state (idle/busy/unknown) and revision.
        """
        state = "unknown"
        try:
            if self.process.is_alive:
                # Check if process is waiting for input
                pgid = self.process.foreground_pgid()
                if pgid is not None:
                    try:
                        waiting = self.process.waits_for_input()
                        if waiting:
                            state = "idle"
                        else:
                            state = "busy"
                    except Exception:
                        state = "unknown"
                else:
                    state = "unknown"
            else:
                state = "idle"
        except Exception:
            state = "unknown"

        # bump revision when state changes
        if state != self.activity_state:
            self.activity_state = state
            self.activity_revision += 1
        return {"state": self.activity_state, "revision": self.activity_revision}


@dataclass(frozen=True, slots=True)
class TerminalRead:
    """The result of one read of a terminal session's output."""

    #: The buffered output the read returned.
    output: str
    #: Whether output was left in the buffer after the read.
    truncated: bool
    #: The number of bytes dropped because the buffer reached its cap.
    dropped_bytes: int
    #: Whether the child is still running.
    alive: bool


@dataclass(frozen=True, slots=True)
class WaitObservation:
    """What one observation of a session's foreground state found."""

    #: Whether the child's process is still running.
    alive: bool
    #: Whether the session is blocked waiting for input.
    waiting_for_input: bool
    #: Whether the session produced output since the write.
    produced_output: bool
    #: The number of observations in a row that found the session waiting.
    waiting_streak: int
    #: The seconds since the write was sent.
    elapsed_seconds: float
    #: The seconds since the session last produced output.
    idle_seconds: float


@dataclass(frozen=True, slots=True)
class TerminalJob:
    """One background write to a terminal session.

    A job has the same fields the conversation's other background work
    reports, so one reader can present both, plus the fields that describe
    what the write did to the session.
    """

    #: The job's identifier.
    job_id: str
    #: The session the job writes to.
    session_id: str
    #: The tenant that owns the job.
    tenant_id: uuid.UUID
    #: The user that owns the job.
    user_id: uuid.UUID
    #: The conversation that owns the job.
    conversation_id: uuid.UUID
    #: The job's status: running, completed, or failed.
    status: str
    #: The number of bytes the write sent.
    written_bytes: int | None
    #: The reason the write settled with.
    wait_reason: str | None
    #: The failure the job ran into.
    error: str | None
    #: The wall-clock time the job was created.
    created_at: datetime
    #: The wall-clock time the job started.
    started_at: datetime | None
    #: The wall-clock time the job ended.
    completed_at: datetime | None
    #: The agent that owns the session this job writes to.
    agent_id: uuid.UUID | None = None

    def owned_by(
        self,
        *,
        tenant_id: uuid.UUID,
        user_id: uuid.UUID,
        conversation_id: uuid.UUID,
        agent_id: uuid.UUID | None | object = _ANY_AGENT,
    ) -> bool:
        """Report whether one caller owns the job.

        Args:
            tenant_id: The calling tenant.
            user_id: The calling user.
            conversation_id: The calling conversation.

        Returns:
            True when the job belongs to the caller.
        """
        return (
            self.tenant_id == tenant_id
            and self.user_id == user_id
            and self.conversation_id == conversation_id
            and (agent_id is _ANY_AGENT or self.agent_id == agent_id)
        )


class TerminalJobStore:
    """The background terminal writes one deployment is running.

    The store owns the jobs and the tasks that run them, so a job outlives
    the tool call that started it and its task is not collected while it
    runs.
    """

    def __init__(self) -> None:
        """Create a store without jobs."""
        self._jobs: dict[str, TerminalJob] = {}
        self._tasks: set[asyncio.Task[None]] = set()

    def create(
        self,
        *,
        session_id: str,
        tenant_id: uuid.UUID,
        user_id: uuid.UUID,
        conversation_id: uuid.UUID,
        agent_id: uuid.UUID | None,
    ) -> TerminalJob:
        """Record a new job and return it.

        Args:
            session_id: The session the job writes to.
            tenant_id: The tenant that owns the job.
            user_id: The user that owns the job.
            conversation_id: The conversation that owns the job.

        Returns:
            The new job.
        """
        now = datetime.now(UTC)
        job = TerminalJob(
            job_id=uuid.uuid4().hex,
            session_id=session_id,
            tenant_id=tenant_id,
            user_id=user_id,
            conversation_id=conversation_id,
            agent_id=agent_id,
            status="running",
            written_bytes=None,
            wait_reason=None,
            error=None,
            created_at=now,
            started_at=now,
            completed_at=None,
        )
        self._jobs[job.job_id] = job
        return job

    def track(self, task: asyncio.Task[None]) -> None:
        """Keep a running task alive until it ends.

        Args:
            task: The task that runs a job.
        """
        self._tasks.add(task)
        task.add_done_callback(self._tasks.discard)

    def complete(self, job_id: str, *, written_bytes: int, wait_reason: str) -> None:
        """Record the outcome of a job that finished.

        Args:
            job_id: The job's identifier.
            written_bytes: The number of bytes the write sent.
            wait_reason: The reason the write settled with.
        """
        self._update(
            job_id,
            status="completed",
            written_bytes=written_bytes,
            wait_reason=wait_reason,
            completed_at=datetime.now(UTC),
        )

    def fail(self, job_id: str, *, error: str) -> None:
        """Record the failure of a job.

        Args:
            job_id: The job's identifier.
            error: The failure the job ran into.
        """
        self._update(job_id, status="failed", error=error, completed_at=datetime.now(UTC))

    def get(
        self,
        job_id: str,
        *,
        tenant_id: uuid.UUID,
        user_id: uuid.UUID,
        conversation_id: uuid.UUID,
        agent_id: uuid.UUID | None | object = _ANY_AGENT,
    ) -> TerminalJob | None:
        """Return one job the caller owns.

        Args:
            job_id: The job's identifier.
            tenant_id: The calling tenant.
            user_id: The calling user.
            conversation_id: The calling conversation.

        Returns:
            The job, or None when no job with that id belongs to the caller.
        """
        job = self._jobs.get(str(job_id))
        if job is None or not job.owned_by(
            tenant_id=tenant_id,
            user_id=user_id,
            conversation_id=conversation_id,
            agent_id=agent_id,
        ):
            return None
        return job

    def list(
        self,
        *,
        tenant_id: uuid.UUID,
        user_id: uuid.UUID,
        conversation_id: uuid.UUID,
    ) -> TerminalJobList:
        """Return the caller's jobs, oldest first.

        Args:
            tenant_id: The calling tenant.
            user_id: The calling user.
            conversation_id: The calling conversation.

        Returns:
            The caller's jobs.
        """
        return sorted(
            (
                job
                for job in self._jobs.values()
                if job.owned_by(
                    tenant_id=tenant_id,
                    user_id=user_id,
                    conversation_id=conversation_id,
                )
            ),
            key=lambda job: job.created_at,
        )

    async def cancel_all(self) -> None:
        """Stop every task that runs a job."""
        tasks = list(self._tasks)
        for task in tasks:
            task.cancel()
        for task in tasks:
            with contextlib.suppress(asyncio.CancelledError):
                await task
        self._tasks.clear()

    def _update(self, job_id: str, **changes: Any) -> None:
        """Replace one job's fields.

        Args:
            job_id: The job's identifier.
            changes: The fields to replace.
        """
        job = self._jobs.get(job_id)
        if job is None:
            return
        self._jobs[job_id] = replace(job, **changes)
