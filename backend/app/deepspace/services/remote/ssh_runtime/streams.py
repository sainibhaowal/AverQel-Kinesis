from __future__ import annotations

from typing import Any

from .shared import (
    _STREAM_REGISTRY,
    DEFAULT_READ_BYTES,
    MAX_READ_BYTES,
    STREAM_SESSION_PREFIX,
    UTC,
    OutputBuffer,
    Path,
    Sequence,
    SshHost,
    SshRuntimeError,
    SshTerminalNotFoundError,
    SshTrust,
    SubprocessStdio,
    asyncio,
    build_remote_command,
    build_ssh_argv,
    contextlib,
    dataclass,
    datetime,
    field,
    prepare_trust,
    remote_environment,
    time,
    uuid,
)  # noqa: F401  # noqa: F401
from .terminals import (
    _drain_stream,
)  # noqa: F401


@dataclass(slots=True)
class SshStreamSession:
    """One live streaming command session.

    The session owns a command that is still running on a host.  Its
    output arrives while the command runs, and the session belongs to the
    tenant, user, and conversation that started it.
    """

    #: The session's opaque identifier.
    id: str
    #: The tenant that owns the session.
    tenant_id: uuid.UUID
    #: The user that owns the session.
    user_id: uuid.UUID
    #: The conversation that owns the session.
    conversation_id: uuid.UUID
    #: The host the command runs on.
    host: SshHost
    #: The connection that drives the command.
    process: asyncio.subprocess.Process
    #: The trust settings the connection uses.
    trust: SshTrust
    #: The buffered output the command produced.
    stdout: OutputBuffer = field(default_factory=OutputBuffer)
    #: The buffered diagnostics the command produced.
    stderr: OutputBuffer = field(default_factory=OutputBuffer)
    #: The wall-clock time the session was opened.
    created_at: datetime = field(default_factory=lambda: datetime.now(UTC))
    #: The wall-clock time of the session's last use.
    last_used_at: datetime = field(default_factory=lambda: datetime.now(UTC))
    #: The idle time after which the session is swept.
    idle_timeout_seconds: float = 300.0
    #: The monotonic deadline after which the session is swept.
    idle_deadline: float = field(default_factory=time.monotonic)
    #: The event that reports that the command produced output.
    wakeup: asyncio.Event = field(default_factory=asyncio.Event)
    _readers: list[asyncio.Task[None]] = field(default_factory=list, init=False, repr=False)
    _closed: bool = field(default=False, init=False, repr=False)

    def owned_by(
        self,
        *,
        tenant_id: uuid.UUID,
        user_id: uuid.UUID,
        conversation_id: uuid.UUID,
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
        )

    @property
    def running(self) -> bool:
        """Report whether the command is still running."""
        return not self._closed and getattr(self.process, "returncode", None) is None

    def touch(self) -> None:
        """Extend the idle deadline and record the time of this use."""
        self.idle_deadline = time.monotonic() + self.idle_timeout_seconds
        self.last_used_at = datetime.now(UTC)

    def start_readers(self) -> None:
        """Begin collecting what the command prints."""
        self._readers = [
            asyncio.create_task(_drain_stream(self.process.stdout, self.stdout, self.wakeup)),
            asyncio.create_task(_drain_stream(self.process.stderr, self.stderr, self.wakeup)),
        ]

    async def close(self) -> None:
        """End the command and release the session's resources."""
        if self._closed:
            return
        self._closed = True
        for reader in self._readers:
            reader.cancel()
        for reader in self._readers:
            with contextlib.suppress(asyncio.CancelledError):
                await reader
        self._readers = []
        stdin = getattr(self.process, "stdin", None)
        if stdin is not None:
            with contextlib.suppress(BrokenPipeError, ConnectionResetError, RuntimeError):
                stdin.close()
        if getattr(self.process, "returncode", None) is None:
            with contextlib.suppress(ProcessLookupError, OSError):
                self.process.terminate()
            with contextlib.suppress(TimeoutError):
                await asyncio.wait_for(self.process.wait(), timeout=2.0)
        _ssh_facade().release_trust(self.trust)


@dataclass(frozen=True, slots=True)
class SshStreamRead:
    """The result of one read of a streaming command session.

    Attributes:
        stdout: The output the read returned.
        stderr: The diagnostics the read returned.
        exit_code: The command's exit code, or None while it runs.
        running: Whether the command is still running.
        truncated: Whether output was left in the buffer after the read.
    """

    stdout: str
    stderr: str
    exit_code: int | None
    running: bool
    truncated: bool


class SshStreamRegistry:
    """The registry of live streaming command sessions."""

    def __init__(
        self,
        *,
        max_sessions: int = 16,
        idle_timeout_seconds: float = 300.0,
    ) -> None:
        """Create the registry.

        Args:
            max_sessions: The number of live sessions the deployment may
                hold.
            idle_timeout_seconds: The idle time after which a session is
                swept.
        """
        self._sessions: dict[str, SshStreamSession] = {}
        self.max_sessions = max(1, int(max_sessions))
        self.idle_timeout_seconds = max(0.0, float(idle_timeout_seconds))

    async def open(
        self,
        *,
        tenant_id: uuid.UUID,
        user_id: uuid.UUID,
        conversation_id: uuid.UUID,
        host: SshHost,
        command: str,
        key_directory: Path,
    ) -> SshStreamSession:
        """Start one command that streams its output.

        Args:
            tenant_id: The tenant that owns the session.
            user_id: The user that owns the session.
            conversation_id: The conversation that owns the session.
            host: The host to reach.
            command: The command to run.
            key_directory: The directory the deployment keeps its private
                keys in.

        Returns:
            The live session.

        Raises:
            SshRuntimeError: When the command could not be started.
        """
        await self.sweep()
        if len(self._sessions) >= self.max_sessions:
            raise SshRuntimeError(
                "This deployment already holds its maximum number of live streaming sessions."
            )
        trust = prepare_trust(host, key_directory=key_directory)
        argv = build_ssh_argv(
            host,
            command=build_remote_command(host, command),
            key_path=trust.key_path,
            known_hosts_path=trust.known_hosts_path,
        )
        try:
            process_handle = await _ssh_facade().spawn_with_stdio(
                argv,
                parent_environment=remote_environment(),
                stdio=SubprocessStdio(stdin="ignore", stdout="pipe", stderr="pipe"),
            )
            process = process_handle.process
        except OSError as exc:
            _ssh_facade().release_trust(trust)
            raise SshRuntimeError("The SSH client could not be started.") from exc
        session = SshStreamSession(
            id=f"{STREAM_SESSION_PREFIX}{uuid.uuid4().hex}",
            tenant_id=tenant_id,
            user_id=user_id,
            conversation_id=conversation_id,
            host=host,
            process=process,
            trust=trust,
            idle_timeout_seconds=self.idle_timeout_seconds,
        )
        session.touch()
        session.start_readers()
        self._sessions[session.id] = session
        return session

    def get(
        self,
        session_id: str,
        *,
        tenant_id: uuid.UUID,
        user_id: uuid.UUID,
        conversation_id: uuid.UUID,
    ) -> SshStreamSession:
        """Return one session the caller owns.

        Args:
            session_id: The session's identifier.
            tenant_id: The calling tenant.
            user_id: The calling user.
            conversation_id: The calling conversation.

        Returns:
            The live session.

        Raises:
            SshTerminalNotFoundError: When no session with that id belongs
                to the caller.
        """
        session = self._sessions.get(str(session_id))
        if session is None or not session.owned_by(
            tenant_id=tenant_id,
            user_id=user_id,
            conversation_id=conversation_id,
        ):
            raise SshTerminalNotFoundError("No such streaming session.")
        return session

    async def read(
        self,
        session_id: str,
        *,
        tenant_id: uuid.UUID,
        user_id: uuid.UUID,
        conversation_id: uuid.UUID,
        max_bytes: int = DEFAULT_READ_BYTES,
        wait_seconds: float = 0.0,
    ) -> SshStreamRead:
        """Read the output one streaming command has produced.

        A wait ends as soon as the command produced output, so a caller
        that waits for the first line does not have to wait for the whole
        command.

        Args:
            session_id: The session's identifier.
            tenant_id: The calling tenant.
            user_id: The calling user.
            conversation_id: The calling conversation.
            max_bytes: The largest number of bytes to return.
            wait_seconds: The longest the read waits for output.

        Returns:
            The output and the state of the command.

        Raises:
            SshTerminalNotFoundError: When no session with that id belongs
                to the caller.
        """
        session = self.get(
            session_id,
            tenant_id=tenant_id,
            user_id=user_id,
            conversation_id=conversation_id,
        )
        session.touch()
        limit = max(1, min(int(max_bytes), MAX_READ_BYTES))
        deadline = time.monotonic() + max(0.0, float(wait_seconds))
        stdout = ""
        stderr = ""
        while True:
            session.wakeup.clear()
            stdout = session.stdout.read(limit)
            stderr = session.stderr.read(limit)
            if stdout or stderr or not session.running:
                break
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                break
            with contextlib.suppress(TimeoutError):
                await asyncio.wait_for(session.wakeup.wait(), timeout=remaining)
        return SshStreamRead(
            stdout=stdout,
            stderr=stderr,
            exit_code=session.process.returncode,
            running=session.running,
            truncated=session.stdout.pending_bytes > 0,
        )

    async def close(
        self,
        session_id: str,
        *,
        tenant_id: uuid.UUID,
        user_id: uuid.UUID,
        conversation_id: uuid.UUID,
    ) -> bool:
        """Close one session and forget it.

        Args:
            session_id: The session's identifier.
            tenant_id: The calling tenant.
            user_id: The calling user.
            conversation_id: The calling conversation.

        Returns:
            True when a session was closed.
        """
        session = self._sessions.get(str(session_id))
        if session is None or not session.owned_by(
            tenant_id=tenant_id,
            user_id=user_id,
            conversation_id=conversation_id,
        ):
            return False
        await self._shutdown(session)
        return True

    async def close_all(self) -> int:
        """Close every live session of the deployment.

        Returns:
            The number of sessions that were closed.
        """
        sessions = list(self._sessions.values())
        for session in sessions:
            await self._shutdown(session)
        return len(sessions)

    async def sweep(self) -> Sequence[str]:
        """Close the sessions that exceeded their idle lifetime.

        Returns:
            The identifiers of the sessions that were closed.
        """
        now = time.monotonic()
        expired = [session for session in self._sessions.values() if session.idle_deadline <= now]
        for session in expired:
            await self._shutdown(session)
        return [session.id for session in expired]

    async def _shutdown(self, session: SshStreamSession) -> None:
        """End one session's command and forget the session.

        Args:
            session: The session to close.
        """
        self._sessions.pop(session.id, None)
        await session.close()


def ssh_stream_registry() -> SshStreamRegistry:
    """Return the process-wide streaming command registry.

    Returns:
        The registry that owns this deployment's live streaming sessions.
    """
    global _STREAM_REGISTRY
    if _STREAM_REGISTRY is None:
        _STREAM_REGISTRY = SshStreamRegistry()
    return _STREAM_REGISTRY


def _ssh_facade() -> Any:
    from app.deepspace.services.remote import ssh_runtime as _m

    return _m
