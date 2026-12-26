from __future__ import annotations

from .jobs import TerminalJob, TerminalJobStore, TerminalRead, TerminalSession
from .process import NativeTerminalBackend
from .shared import (
    _ANY_AGENT,
    DEFAULT_IDLE_TIMEOUT_SECONDS,
    DEFAULT_MAX_BUFFER_BYTES,
    DEFAULT_MAX_SESSIONS,
    DEFAULT_MAX_SESSIONS_PER_CONVERSATION,
    DEFAULT_READ_BYTES,
    MAX_READ_BYTES,
    MAX_WAIT_SECONDS,
    UTC,
    Any,
    Path,
    SandboxUnavailableError,
    Sequence,
    ShellKind,
    TerminalBackend,
    TerminalBackendRegistry,
    TerminalBackendSpawnSpec,
    TerminalError,
    TerminalJobList,
    TerminalLimitError,
    TerminalNotFoundError,
    TerminalSessionList,
    WaitReason,
    _build_argv,
    _resolve_working_directory,
    _sandbox_mode,
    _setting_float,
    _setting_int,
    asyncio,
    build_sandbox_command,
    build_session_environment,
    builtins,
    cast,
    datetime,
    runner_options,
    sys,
    time,
    uuid,
    workspace_root_for,
)  # noqa: F401  # noqa: F401  # noqa: F401


class TerminalManager:
    """The registry of live terminal sessions.

    The manager bounds the sessions one deployment may hold and the sessions
    one conversation may hold, sweeps the sessions that went idle, and answers
    every request for a session only to the tenant, user, and conversation
    that own it.
    """

    def __init__(
        self,
        *,
        max_sessions_per_conversation: int = DEFAULT_MAX_SESSIONS_PER_CONVERSATION,
        max_sessions: int = DEFAULT_MAX_SESSIONS,
        idle_timeout_seconds: float = DEFAULT_IDLE_TIMEOUT_SECONDS,
        backend_registry: TerminalBackendRegistry | None = None,
    ) -> None:
        """Create the manager.

        Args:
            max_sessions_per_conversation: The number of live sessions one
                conversation may hold.
            max_sessions: The number of live sessions the deployment may
                hold.
            idle_timeout_seconds: The idle time after which a session is
                swept.
            backend_registry: Trusted registry used for every process spawn;
                an empty registry receives the native backend.
        """
        self._sessions: dict[str, TerminalSession] = {}
        self._jobs = TerminalJobStore()
        self.max_sessions_per_conversation = max(1, int(max_sessions_per_conversation))
        self.max_sessions = max(1, int(max_sessions))
        self.idle_timeout_seconds = max(0.0, float(idle_timeout_seconds))
        self.backend_registry = backend_registry or TerminalBackendRegistry()
        if not self.backend_registry.list_backends():
            self.backend_registry.register("native", NativeTerminalBackend(), default=True)

    def register_backend(
        self, name: str, backend: TerminalBackend, *, default: bool = False
    ) -> None:
        """Register an alternate terminal provider for trusted runtime wiring."""
        self.backend_registry.register(name, backend, default=default)

    async def open(
        self,
        *,
        tenant_id: uuid.UUID,
        user_id: uuid.UUID,
        conversation_id: uuid.UUID,
        agent_id: uuid.UUID | None = None,
        settings: Any,
        shell: ShellKind = "bash",
        cwd: str | None = None,
        command: str | None = None,
        workspace_root: Path | None = None,
        permission_mode: str | None = None,
        rows: int = 40,
        columns: int = 160,
    ) -> TerminalSession:
        """Open one terminal session.

        Args:
            tenant_id: The tenant that owns the session.
            user_id: The user that owns the session.
            conversation_id: The conversation that owns the session.
            settings: The deployment settings in force.
            shell: The shell kind to run.
            cwd: The workspace-relative directory to run in.
            command: The command to run at startup, or None for an
                interactive shell.
            workspace_root: The workspace the session is confined to.  The
                caller passes the workspace the conversation works in; without
                one the session starts in the account's default workspace.
            permission_mode: The already-capped access mode to enforce.
            rows: Initial terminal height in character rows.
            columns: Initial terminal width in character columns.

        Returns:
            The live session.

        Raises:
            TerminalLimitError: When a session limit is reached.
            TerminalError: When the initial terminal dimensions are invalid.
            WorkspacePathError: When the working directory leaves the
                workspace.
            WorkspaceUnavailableError: When the deployment has no workspace.
            ShellUnavailableError: When the host has no such shell.
        """
        if (
            isinstance(rows, bool)
            or not isinstance(rows, int)
            or isinstance(columns, bool)
            or not isinstance(columns, int)
            or not 1 <= rows <= 500
            or not 1 <= columns <= 500
        ):
            raise TerminalError("Terminal dimensions must be between 1 and 500.")
        await self.sweep()
        max_per_conversation = _setting_int(
            settings,
            "deepspace_terminal_max_sessions_per_conversation",
            self.max_sessions_per_conversation,
        )
        max_total = _setting_int(settings, "deepspace_terminal_max_sessions", self.max_sessions)
        idle_timeout = _setting_float(
            settings,
            "deepspace_terminal_idle_timeout_seconds",
            self.idle_timeout_seconds,
        )
        max_buffer_bytes = _setting_int(
            settings,
            "deepspace_terminal_max_output_bytes",
            DEFAULT_MAX_BUFFER_BYTES,
        )
        live = self.list(tenant_id=tenant_id, user_id=user_id, conversation_id=conversation_id)
        if len(live) >= max_per_conversation:
            raise TerminalLimitError(
                f"This conversation already holds {len(live)} live terminal sessions; "
                "close one before opening another."
            )
        if len(self._sessions) >= max_total:
            raise TerminalLimitError(
                "This deployment already holds its maximum number of live terminal sessions."
            )
        workspace = (
            workspace_root
            if workspace_root is not None
            else workspace_root_for(settings, tenant_id, user_id)
        )
        mode = str(permission_mode or _sandbox_mode(settings))
        working_dir = _resolve_working_directory(workspace, cwd, mode)
        native_argv = _build_argv(shell, command)
        if mode == "danger-full-access":
            argv = native_argv
        else:
            sandbox = build_sandbox_command(
                settings,
                native_argv,
                workspace=workspace,
                cwd=working_dir,
                read_only=mode == "read-only",
                network=False if mode == "read-only" else None,
            )
            full_file_isolation = sandbox.backend in {"bwrap", "sandbox-exec"}
            if not sandbox.sandboxed or (
                mode in {"read-only", "workspace-write"} and not full_file_isolation
            ):
                if sandbox.sandboxed:
                    raise SandboxUnavailableError(
                        platform=sys.platform,
                        options=runner_options(),
                        message=(
                            f"{mode} mode needs a sandbox that enforces its filesystem and network "
                            f"boundary. The available {sandbox.backend} runner does not provide "
                            "that boundary; install bubblewrap or use a platform runner with full "
                            "filesystem and network isolation."
                        ),
                    )
                raise SandboxUnavailableError(platform=sys.platform, options=runner_options())
            argv = sandbox.argv
        env = build_session_environment(
            workspace=workspace,
            shell=shell,
            mode=mode,
        )
        process = await self.backend_registry.get().spawn(
            TerminalBackendSpawnSpec(
                owner={
                    "tenant_id": tenant_id,
                    "user_id": user_id,
                    "conversation_id": conversation_id,
                    "agent_id": agent_id,
                },
                cwd=str(working_dir),
                command=command,
                argv=tuple(argv),
                shell=shell,
                rows=rows,
                cols=columns,
                max_buffer_bytes=max_buffer_bytes,
                idle_timeout_seconds=idle_timeout,
                env=env,
            )
        )
        now = datetime.now(UTC)
        session = TerminalSession(
            id=uuid.uuid4().hex,
            tenant_id=tenant_id,
            user_id=user_id,
            conversation_id=conversation_id,
            agent_id=agent_id,
            shell=shell,
            cwd=working_dir,
            process=process,
            created_at=now,
            last_used_at=now,
            pty=process.pty,
            permission_mode=mode,
        )
        self._sessions[session.id] = session
        try:
            from app.deepspace.services.remote.pty_daemon import (
                PersistedPTYRecord,
                register_pty_session,
            )

            register_pty_session(
                PersistedPTYRecord(
                    session_id=session.id,
                    tenant_id=str(tenant_id),
                    user_id=str(user_id),
                    conversation_id=str(conversation_id),
                    shell=str(shell),
                    cwd=str(working_dir),
                    pid=int(getattr(process, "pid", 0) or 0),
                    pty=bool(process.pty),
                    created_at=now.isoformat(),
                    last_used_at=now.isoformat(),
                ),
                settings=settings,
            )
        except Exception:  # noqa: BLE001
            pass
        return session

    def get(
        self,
        session_id: str,
        *,
        tenant_id: uuid.UUID,
        user_id: uuid.UUID,
        conversation_id: uuid.UUID,
        agent_id: uuid.UUID | None | object = _ANY_AGENT,
    ) -> TerminalSession:
        """Return one session the caller owns.

        Args:
            session_id: The session's identifier.
            tenant_id: The calling tenant.
            user_id: The calling user.
            conversation_id: The calling conversation.

        Returns:
            The live session.

        Raises:
            TerminalNotFoundError: When no session with that id belongs to
                the caller.
        """
        session = self._sessions.get(str(session_id))
        if session is None or not session.owned_by(
            tenant_id=tenant_id,
            user_id=user_id,
            conversation_id=conversation_id,
            agent_id=agent_id,
        ):
            raise TerminalNotFoundError("No such terminal session.")
        return session

    def owns_identity(
        self,
        session_id: str,
        *,
        tenant_id: uuid.UUID,
        user_id: uuid.UUID,
    ) -> bool:
        """Check whether a live terminal id belongs to this tenant and user."""
        session = self._sessions.get(str(session_id))
        return bool(
            session is not None and session.tenant_id == tenant_id and session.user_id == user_id
        )

    def list(
        self,
        *,
        tenant_id: uuid.UUID,
        user_id: uuid.UUID,
        conversation_id: uuid.UUID,
        agent_id: uuid.UUID | None | object = _ANY_AGENT,
    ) -> TerminalSessionList:
        """Return the live sessions of one conversation.

        Args:
            tenant_id: The calling tenant.
            user_id: The calling user.
            conversation_id: The calling conversation.

        Returns:
            The conversation's live sessions, oldest first.
        """
        return sorted(
            (
                session
                for session in self._sessions.values()
                if session.owned_by(
                    tenant_id=tenant_id,
                    user_id=user_id,
                    conversation_id=conversation_id,
                    agent_id=agent_id,
                )
            ),
            key=lambda session: session.created_at,
        )

    def list_sessions(
        self,
        *,
        tenant_id: uuid.UUID,
        user_id: uuid.UUID,
        conversation_id: uuid.UUID,
    ) -> TerminalSessionList:
        return self.list(tenant_id=tenant_id, user_id=user_id, conversation_id=conversation_id)

    def list_all_sessions(self) -> builtins.list[TerminalSession]:
        return builtins.list(self._sessions.values())

    async def read(
        self,
        session_id: str,
        *,
        tenant_id: uuid.UUID,
        user_id: uuid.UUID,
        conversation_id: uuid.UUID,
        agent_id: uuid.UUID | None | object = _ANY_AGENT,
        max_bytes: int = DEFAULT_READ_BYTES,
    ) -> TerminalRead:
        """Read the buffered output of one session.

        Args:
            session_id: The session's identifier.
            tenant_id: The calling tenant.
            user_id: The calling user.
            conversation_id: The calling conversation.
            max_bytes: The largest number of bytes to return.

        Returns:
            The output and the state of the session.

        Raises:
            TerminalNotFoundError: When no session with that id belongs to
                the caller.
        """
        session = self.get(
            session_id,
            tenant_id=tenant_id,
            user_id=user_id,
            conversation_id=conversation_id,
            agent_id=agent_id,
        )
        session.process.touch()
        limit = max(1, min(int(max_bytes), MAX_READ_BYTES))
        output = session.process.read(limit)
        if output:
            try:
                from app.deepspace.services.remote.pty_daemon import append_pty_log

                append_pty_log(session_id, output)
            except Exception:  # noqa: BLE001
                pass
        return TerminalRead(
            output=output,
            truncated=session.process.pending_bytes > 0,
            dropped_bytes=session.process.buffer.dropped_bytes,
            alive=session.process.is_alive,
        )

    def subscribe(
        self,
        session_id: str,
        *,
        tenant_id: uuid.UUID,
        user_id: uuid.UUID,
        conversation_id: uuid.UUID,
        agent_id: uuid.UUID | None | object = _ANY_AGENT,
    ) -> tuple[TerminalSession, str, asyncio.Queue[bytes | None]]:
        """Subscribe to one owned session's live output.

        The buffered output is consumed before the subscription starts, so a
        WebSocket receives each byte exactly once even when the shell prints
        between the REST open request and the stream handshake.

        Args:
            session_id: The session to stream.
            tenant_id: The calling tenant.
            user_id: The calling user.
            conversation_id: The conversation that owns the session.

        Returns:
            The session, buffered output, and live output queue.
        """
        session = self.get(
            session_id,
            tenant_id=tenant_id,
            user_id=user_id,
            conversation_id=conversation_id,
            agent_id=agent_id,
        )
        session.process.touch()
        initial_output = session.process.read(DEFAULT_MAX_BUFFER_BYTES)
        queue = session.process.subscribe()
        return session, initial_output, queue

    def unsubscribe(self, session: TerminalSession, queue: asyncio.Queue[bytes | None]) -> None:
        """Stop one live output subscription.

        Args:
            session: The session that owns the subscription.
            queue: The queue returned by :meth:`subscribe`.
        """
        session.process.unsubscribe(queue)

    async def resize(
        self,
        session_id: str,
        *,
        tenant_id: uuid.UUID,
        user_id: uuid.UUID,
        conversation_id: uuid.UUID,
        agent_id: uuid.UUID | None | object = _ANY_AGENT,
        columns: int,
        rows: int,
    ) -> None:
        """Resize one owned terminal session.

        Args:
            session_id: The session to resize.
            tenant_id: The calling tenant.
            user_id: The calling user.
            conversation_id: The conversation that owns the session.
            columns: The number of terminal columns.
            rows: The number of terminal rows.
        """
        session = self.get(
            session_id,
            tenant_id=tenant_id,
            user_id=user_id,
            conversation_id=conversation_id,
            agent_id=agent_id,
        )
        session.process.resize(columns=columns, rows=rows)
        session.process.touch()

    async def write(
        self,
        session_id: str,
        *,
        tenant_id: uuid.UUID,
        user_id: uuid.UUID,
        conversation_id: uuid.UUID,
        agent_id: uuid.UUID | None | object = _ANY_AGENT,
        data: str,
    ) -> int:
        """Send input to one session.

        Args:
            session_id: The session's identifier.
            tenant_id: The calling tenant.
            user_id: The calling user.
            conversation_id: The calling conversation.
            data: The text to send.

        Returns:
            The number of bytes sent.

        Raises:
            TerminalNotFoundError: When no session with that id belongs to
                the caller.
            TerminalError: When the session has no usable input stream.
        """
        session = self.get(
            session_id,
            tenant_id=tenant_id,
            user_id=user_id,
            conversation_id=conversation_id,
            agent_id=agent_id,
        )
        written = await session.process.write(data)
        session.process.touch()
        return written

    async def wait_for_reason(
        self,
        session_id: str,
        *,
        tenant_id: uuid.UUID,
        user_id: uuid.UUID,
        conversation_id: uuid.UUID,
        agent_id: uuid.UUID | None | object = _ANY_AGENT,
        wait_seconds: int = 0,
    ) -> WaitReason:
        """Report why one session settled after a write.

        Without a wait the session has nothing to report, so the reason is
        ``sent`` unless the session's process is already gone.  A wait
        observes the session until it asks for more input, goes quiet, runs
        out of time, or ends.

        Args:
            session_id: The session's identifier.
            tenant_id: The calling tenant.
            user_id: The calling user.
            conversation_id: The calling conversation.
            wait_seconds: How long to wait for the session to settle.

        Returns:
            The reason the session settled with.

        Raises:
            TerminalNotFoundError: When no session with that id belongs to
                the caller.
        """
        session = self.get(
            session_id,
            tenant_id=tenant_id,
            user_id=user_id,
            conversation_id=conversation_id,
            agent_id=agent_id,
        )
        if wait_seconds <= 0:
            return "sent" if session.process.is_running else "session_exit"
        return await _term_facade()._wait_for_reason(  # type: ignore[no-any-return]
            session.process,
            budget_seconds=float(wait_seconds),
        )

    async def signal(
        self,
        session_id: str,
        *,
        tenant_id: uuid.UUID,
        user_id: uuid.UUID,
        conversation_id: uuid.UUID,
        agent_id: uuid.UUID | None | object = _ANY_AGENT,
        sig: int,
    ) -> bool:
        """Send a signal to one session's foreground process group.

        Args:
            session_id: The session's identifier.
            tenant_id: The calling tenant.
            user_id: The calling user.
            conversation_id: The calling conversation.
            sig: The signal to send.

        Returns:
            True when the signal reached the process group.

        Raises:
            TerminalNotFoundError: When no session with that id belongs to
                the caller.
        """
        session = self.get(
            session_id,
            tenant_id=tenant_id,
            user_id=user_id,
            conversation_id=conversation_id,
            agent_id=agent_id,
        )
        delivered = session.process.signal(sig)
        session.process.touch()
        return delivered

    async def start_background_write(
        self,
        session_id: str,
        *,
        tenant_id: uuid.UUID,
        user_id: uuid.UUID,
        conversation_id: uuid.UUID,
        agent_id: uuid.UUID | None | object = _ANY_AGENT,
        data: str,
    ) -> TerminalJob:
        """Hand a write to a background job and return the job.

        The job sends the input and waits for the session to settle, so a
        write that takes minutes does not hold the turn that started it.

        Args:
            session_id: The session's identifier.
            tenant_id: The tenant that owns the session.
            user_id: The user that owns the session.
            conversation_id: The conversation that owns the session.
            agent_id: The agent that owns the session, including the root scope.
            data: The text to send.

        Returns:
            The job that runs the write.

        Raises:
            TerminalNotFoundError: When no session with that id belongs to
                the caller.
        """
        session = self.get(
            session_id,
            tenant_id=tenant_id,
            user_id=user_id,
            conversation_id=conversation_id,
            agent_id=agent_id,
        )
        job = self._jobs.create(
            session_id=session.id,
            tenant_id=tenant_id,
            user_id=user_id,
            conversation_id=conversation_id,
            agent_id=session.agent_id,
        )
        task = asyncio.create_task(
            self._run_background_write(
                job.job_id,
                session_id=session.id,
                tenant_id=tenant_id,
                user_id=user_id,
                conversation_id=conversation_id,
                agent_id=session.agent_id,
                data=data,
            )
        )
        self._jobs.track(task)
        return job

    def job(
        self,
        job_id: str,
        *,
        tenant_id: uuid.UUID,
        user_id: uuid.UUID,
        conversation_id: uuid.UUID,
        agent_id: uuid.UUID | None | object = _ANY_AGENT,
    ) -> TerminalJob | None:
        """Return one background write the caller owns.

        Args:
            job_id: The job's identifier.
            tenant_id: The calling tenant.
            user_id: The calling user.
            conversation_id: The calling conversation.

        Returns:
            The job, or None when no job with that id belongs to the caller.
        """
        return self._jobs.get(
            job_id,
            tenant_id=tenant_id,
            user_id=user_id,
            conversation_id=conversation_id,
            agent_id=agent_id,
        )

    def jobs(
        self,
        *,
        tenant_id: uuid.UUID,
        user_id: uuid.UUID,
        conversation_id: uuid.UUID,
    ) -> TerminalJobList:
        """Return the caller's background writes, oldest first.

        Args:
            tenant_id: The calling tenant.
            user_id: The calling user.
            conversation_id: The calling conversation.

        Returns:
            The caller's background writes.
        """
        return self._jobs.list(
            tenant_id=tenant_id,
            user_id=user_id,
            conversation_id=conversation_id,
        )

    async def _run_background_write(
        self,
        job_id: str,
        *,
        session_id: str,
        tenant_id: uuid.UUID,
        user_id: uuid.UUID,
        conversation_id: uuid.UUID,
        agent_id: uuid.UUID | None,
        data: str,
    ) -> None:
        """Run one background write and record its outcome.

        Args:
            job_id: The job's identifier.
            session_id: The session the write goes to.
            tenant_id: The tenant that owns the session.
            user_id: The user that owns the session.
            conversation_id: The conversation that owns the session.
            agent_id: The agent that owns the session, including the root scope.
            data: The text to send.
        """
        try:
            written = await self.write(
                session_id,
                tenant_id=tenant_id,
                user_id=user_id,
                conversation_id=conversation_id,
                agent_id=agent_id,
                data=data,
            )
            reason = await self.wait_for_reason(
                session_id,
                tenant_id=tenant_id,
                user_id=user_id,
                conversation_id=conversation_id,
                agent_id=agent_id,
                wait_seconds=MAX_WAIT_SECONDS,
            )
        except TerminalError as exc:
            self._jobs.fail(job_id, error=str(exc))
            return
        self._jobs.complete(job_id, written_bytes=written, wait_reason=reason)

    async def close(
        self,
        session_id: str,
        *,
        tenant_id: uuid.UUID,
        user_id: uuid.UUID,
        conversation_id: uuid.UUID,
        agent_id: uuid.UUID | None | object = _ANY_AGENT,
    ) -> bool:
        """Close one session and forget it.

        Closing a session that is already gone is not an error.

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
            agent_id=agent_id,
        ):
            return False
        await self._shutdown(session)
        try:
            from app.deepspace.services.remote.pty_daemon import unregister_pty_session

            unregister_pty_session(session.id)
        except Exception:  # noqa: BLE001
            pass
        return True

    async def restore_persisted(
        self,
        session_id: str,
        *,
        tenant_id: uuid.UUID,
        user_id: uuid.UUID,
        conversation_id: uuid.UUID,
        settings: Any,
        rows: int = 40,
        columns: int = 160,
    ) -> tuple[TerminalSession, str]:
        """Restore a persisted PTY session into a live session with its scrollback log."""
        from app.deepspace.services.remote.pty_daemon import (
            get_persisted_pty_session,
            read_pty_log,
            unregister_pty_session,
        )

        record = get_persisted_pty_session(
            session_id,
            tenant_id=str(tenant_id),
            user_id=str(user_id),
            conversation_id=str(conversation_id),
            settings=settings,
        )
        if record is None:
            raise TerminalNotFoundError("No such persisted terminal session.")

        scrollback = read_pty_log(session_id, settings=settings)
        shell_val = str(record.get("shell") or "bash")
        cwd_val = str(record.get("cwd") or "")
        session = await self.open(
            tenant_id=tenant_id,
            user_id=user_id,
            conversation_id=conversation_id,
            settings=settings,
            shell=cast(ShellKind, shell_val),
            cwd=cwd_val or None,
            rows=rows,
            columns=columns,
        )
        unregister_pty_session(session_id, settings=settings)
        return session, scrollback

    async def close_all_for_conversation(
        self,
        *,
        tenant_id: uuid.UUID,
        user_id: uuid.UUID,
        conversation_id: uuid.UUID,
    ) -> int:
        """Close every live session of one conversation.

        Args:
            tenant_id: The calling tenant.
            user_id: The calling user.
            conversation_id: The calling conversation.

        Returns:
            The number of sessions that were closed.
        """
        sessions = self.list(
            tenant_id=tenant_id,
            user_id=user_id,
            conversation_id=conversation_id,
        )
        for session in sessions:
            await self._shutdown(session)
        return len(sessions)

    async def close_all(self) -> int:
        """Close every live session of the deployment.

        Returns:
            The number of sessions that were closed.
        """
        await self._jobs.cancel_all()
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
        expired = [
            session for session in self._sessions.values() if session.process.idle_deadline <= now
        ]
        for session in expired:
            await self._shutdown(session)
        return [session.id for session in expired]

    async def _shutdown(self, session: TerminalSession) -> None:
        """End one session's child and forget the session.

        Args:
            session: The session to close.
        """
        self._sessions.pop(session.id, None)
        await session.process.close()


def _term_facade() -> Any:
    from app.deepspace.services.remote import terminals as _m

    return _m
