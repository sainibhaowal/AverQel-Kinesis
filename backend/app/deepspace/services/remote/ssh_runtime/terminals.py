from __future__ import annotations

from typing import Any

from .shared import (
    _TERMINAL_MANAGER,
    DEFAULT_IDLE_TIMEOUT_SECONDS,
    DEFAULT_MAX_SESSIONS,
    DEFAULT_MAX_SESSIONS_PER_CONVERSATION,
    DEFAULT_READ_BYTES,
    MAX_READ_BYTES,
    TERMINAL_SESSION_PREFIX,
    TERMINAL_SIGNAL_CHARACTERS,
    TERMINATING_SIGNALS,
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
    build_ssh_argv,
    build_terminal_command,
    contextlib,
    dataclass,
    datetime,
    field,
    prepare_trust,
    remote_environment,
    time,
    uuid,
)  # noqa: F401  # noqa: F401


async def _drain_stream(
    stream: asyncio.StreamReader | None,
    buffer: OutputBuffer,
    wakeup: asyncio.Event | None = None,
) -> None:
    """Keep one buffer filled with what a stream produced.

    Args:
        stream: The stream to read, or None when the process has none.
        buffer: The buffer the output goes into.
        wakeup: The event that reports that output arrived, or None when
            the reader has no caller waiting for it.
    """
    if stream is None:
        return
    try:
        while True:
            chunk = await stream.read(65_536)
            if not chunk:
                return
            buffer.append(chunk)
            if wakeup is not None:
                wakeup.set()
    except (OSError, ValueError):
        # A stream that ends with an error has nothing more to give; the
        # session keeps the output collected so far.
        return


@dataclass(slots=True)
class SshTerminalSession:
    """One live remote terminal session.

    The session owns an ssh connection that keeps a pseudo-terminal open on
    the host.  The output the host prints is buffered, and the session
    belongs to the tenant, user, and conversation that opened it.
    """

    #: The session's opaque identifier.
    id: str
    #: The tenant that owns the session.
    tenant_id: uuid.UUID
    #: The user that owns the session.
    user_id: uuid.UUID
    #: The conversation that owns the session.
    conversation_id: uuid.UUID
    #: The host the session runs on.
    host: SshHost
    #: The connection that drives the session.
    process: asyncio.subprocess.Process
    #: The trust settings the connection uses.
    trust: SshTrust
    #: The buffered output the host printed.
    stdout: OutputBuffer = field(default_factory=OutputBuffer)
    #: The buffered diagnostics the connection printed.
    stderr: OutputBuffer = field(default_factory=OutputBuffer)
    #: The wall-clock time the session was opened.
    created_at: datetime = field(default_factory=lambda: datetime.now(UTC))
    #: The wall-clock time of the session's last use.
    last_used_at: datetime = field(default_factory=lambda: datetime.now(UTC))
    #: The idle time after which the session is swept.
    idle_timeout_seconds: float = DEFAULT_IDLE_TIMEOUT_SECONDS
    #: The monotonic deadline after which the session is swept.
    idle_deadline: float = field(default_factory=time.monotonic)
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
    def alive(self) -> bool:
        """Report whether the connection is still running."""
        return not self._closed and getattr(self.process, "returncode", None) is None

    def touch(self) -> None:
        """Extend the idle deadline and record the time of this use."""
        self.idle_deadline = time.monotonic() + self.idle_timeout_seconds
        self.last_used_at = datetime.now(UTC)

    def start_readers(self) -> None:
        """Begin collecting what the host prints."""
        self._readers = [
            asyncio.create_task(_drain_stream(self.process.stdout, self.stdout)),
            asyncio.create_task(_drain_stream(self.process.stderr, self.stderr)),
        ]

    async def write(self, data: str) -> int:
        """Send input to the remote session.

        Args:
            data: The text to send.

        Returns:
            The number of bytes sent.

        Raises:
            SshRuntimeError: When the session has no usable input stream.
        """
        stdin = getattr(self.process, "stdin", None)
        if stdin is None:
            raise SshRuntimeError("This remote terminal session has no input stream.")
        payload = data.encode("utf-8")
        try:
            stdin.write(payload)
            await stdin.drain()
        except (BrokenPipeError, ConnectionResetError, RuntimeError) as exc:
            raise SshRuntimeError("This remote terminal session's input stream is closed.") from exc
        return len(payload)

    def signal(self, name: str) -> bool:
        """Send a signal to the remote session.

        A remote session cannot be signalled the way a local one is: the
        process that runs the command lives on the host.  An interrupt, a
        quit, and a stop are delivered through the remote terminal's line
        discipline, which raises them in the remote foreground process
        group.  A termination ends the connection, which tears the remote
        session down.  A continue has no meaning for a session that was
        never stopped, and is not delivered.

        Args:
            name: The signal's name.

        Returns:
            True when the signal reached the remote session.
        """
        character = TERMINAL_SIGNAL_CHARACTERS.get(name)
        if character is not None:
            stdin = getattr(self.process, "stdin", None)
            if stdin is None:
                return False
            try:
                stdin.write(character)
            except (BrokenPipeError, ConnectionResetError, RuntimeError):
                return False
            return True
        if name in TERMINATING_SIGNALS:
            return self._terminate()
        return False

    def _terminate(self) -> bool:
        """End the connection, which ends the remote session.

        Returns:
            True when the connection was running and was ended.
        """
        if getattr(self.process, "returncode", None) is not None:
            return False
        try:
            self.process.terminate()
        except (ProcessLookupError, OSError):
            return False
        return True

    async def close(self) -> None:
        """End the connection and release the session's resources."""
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
class SshTerminalRead:
    """The result of one read of a remote terminal session.

    Attributes:
        output: The buffered output the read returned.
        truncated: Whether output was left in the buffer after the read.
        dropped_bytes: The number of bytes dropped because the buffer
            reached its cap.
        alive: Whether the connection is still running.
    """

    output: str
    truncated: bool
    dropped_bytes: int
    alive: bool


class SshTerminalManager:
    """The registry of live remote terminal sessions.

    The manager bounds the sessions one deployment may hold and the
    sessions one conversation may hold, sweeps the sessions that went idle,
    and answers every request for a session only to the tenant, user, and
    conversation that own it.
    """

    def __init__(
        self,
        *,
        max_sessions_per_conversation: int = DEFAULT_MAX_SESSIONS_PER_CONVERSATION,
        max_sessions: int = DEFAULT_MAX_SESSIONS,
        idle_timeout_seconds: float = DEFAULT_IDLE_TIMEOUT_SECONDS,
    ) -> None:
        """Create the manager.

        Args:
            max_sessions_per_conversation: The number of live sessions one
                conversation may hold.
            max_sessions: The number of live sessions the deployment may
                hold.
            idle_timeout_seconds: The idle time after which a session is
                swept.
        """
        self._sessions: dict[str, SshTerminalSession] = {}
        self.max_sessions_per_conversation = max(1, int(max_sessions_per_conversation))
        self.max_sessions = max(1, int(max_sessions))
        self.idle_timeout_seconds = max(0.0, float(idle_timeout_seconds))

    async def open(
        self,
        *,
        tenant_id: uuid.UUID,
        user_id: uuid.UUID,
        conversation_id: uuid.UUID,
        host: SshHost,
        key_directory: Path,
        idle_timeout_seconds: float | None = None,
    ) -> SshTerminalSession:
        """Open one remote terminal session.

        Args:
            tenant_id: The tenant that owns the session.
            user_id: The user that owns the session.
            conversation_id: The conversation that owns the session.
            host: The host the session runs on.
            key_directory: The directory the deployment keeps its private
                keys in.
            idle_timeout_seconds: The idle time after which the session is
                swept, or None for the manager's own limit.

        Returns:
            The live session.

        Raises:
            SshRuntimeError: When the session could not be opened.
        """
        await self.sweep()
        live = self.list(
            tenant_id=tenant_id,
            user_id=user_id,
            conversation_id=conversation_id,
        )
        if len(live) >= self.max_sessions_per_conversation:
            raise SshRuntimeError(
                f"This conversation already holds {len(live)} live remote terminal "
                "sessions; close one before opening another."
            )
        if len(self._sessions) >= self.max_sessions:
            raise SshRuntimeError(
                "This deployment already holds its maximum number of live remote terminal sessions."
            )
        command = build_terminal_command(host)
        trust = prepare_trust(host, key_directory=key_directory)
        argv = build_ssh_argv(
            host,
            command=command,
            key_path=trust.key_path,
            known_hosts_path=trust.known_hosts_path,
            tty=True,
        )
        try:
            process_handle = await _ssh_facade().spawn_with_stdio(
                argv,
                parent_environment=remote_environment(),
                stdio=SubprocessStdio(stdin="pipe", stdout="pipe", stderr="pipe"),
            )
            process = process_handle.process
        except OSError as exc:
            _ssh_facade().release_trust(trust)
            raise SshRuntimeError("The SSH client could not be started.") from exc
        timeout = self.idle_timeout_seconds
        if idle_timeout_seconds is not None:
            timeout = max(0.0, float(idle_timeout_seconds))
        session = SshTerminalSession(
            id=f"{TERMINAL_SESSION_PREFIX}{uuid.uuid4().hex}",
            tenant_id=tenant_id,
            user_id=user_id,
            conversation_id=conversation_id,
            host=host,
            process=process,
            trust=trust,
            idle_timeout_seconds=timeout,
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
    ) -> SshTerminalSession:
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
            raise SshTerminalNotFoundError("No such remote terminal session.")
        return session

    def list(
        self,
        *,
        tenant_id: uuid.UUID,
        user_id: uuid.UUID,
        conversation_id: uuid.UUID,
    ) -> list[SshTerminalSession]:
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
                )
            ),
            key=lambda session: session.created_at,
        )

    async def read(
        self,
        session_id: str,
        *,
        tenant_id: uuid.UUID,
        user_id: uuid.UUID,
        conversation_id: uuid.UUID,
        max_bytes: int = DEFAULT_READ_BYTES,
    ) -> SshTerminalRead:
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
        output = session.stdout.read(limit)
        return SshTerminalRead(
            output=output,
            truncated=session.stdout.pending_bytes > 0,
            dropped_bytes=session.stdout.dropped_bytes,
            alive=session.alive,
        )

    async def write(
        self,
        session_id: str,
        *,
        tenant_id: uuid.UUID,
        user_id: uuid.UUID,
        conversation_id: uuid.UUID,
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
            SshTerminalNotFoundError: When no session with that id belongs
                to the caller.
            SshRuntimeError: When the session has no usable input stream.
        """
        session = self.get(
            session_id,
            tenant_id=tenant_id,
            user_id=user_id,
            conversation_id=conversation_id,
        )
        written = await session.write(data)
        session.touch()
        return written

    async def signal(
        self,
        session_id: str,
        *,
        tenant_id: uuid.UUID,
        user_id: uuid.UUID,
        conversation_id: uuid.UUID,
        name: str,
    ) -> bool:
        """Send a signal to one session.

        Args:
            session_id: The session's identifier.
            tenant_id: The calling tenant.
            user_id: The calling user.
            conversation_id: The calling conversation.
            name: The signal's name.

        Returns:
            True when the signal reached the remote session.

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
        delivered = session.signal(name)
        session.touch()
        return delivered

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

    async def _shutdown(self, session: SshTerminalSession) -> None:
        """End one session's connection and forget the session.

        Args:
            session: The session to close.
        """
        self._sessions.pop(session.id, None)
        await session.close()


def ssh_terminal_manager() -> SshTerminalManager:
    """Return the process-wide remote terminal manager.

    Returns:
        The manager that owns this deployment's live remote terminal
        sessions.
    """
    global _TERMINAL_MANAGER
    if _TERMINAL_MANAGER is None:
        _TERMINAL_MANAGER = SshTerminalManager()
    return _TERMINAL_MANAGER


def _ssh_facade() -> Any:
    from app.deepspace.services.remote import ssh_runtime as _m

    return _m
