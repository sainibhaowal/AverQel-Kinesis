from __future__ import annotations

from .pty import _WindowsPtyHost, _WindowsPtyProcess
from .shared import (
    DEFAULT_IDLE_TIMEOUT_SECONDS,
    DEFAULT_MAX_BUFFER_BYTES,
    UTC,
    Any,
    Mapping,
    Path,
    Sequence,
    ShellKind,
    ShellUnavailableError,
    TerminalBackend,
    TerminalBackendSession,
    TerminalBackendSpawnSpec,
    TerminalError,
    _child_pids,
    _connect_reader,
    _open_pty,
    _set_pty_size,
    _terminal_foreground_pgid,
    _waits_for_stdin,
    asyncio,
    cast,
    contextlib,
    dataclass,
    datetime,
    deque,
    field,
    logger,
    os,
    signal,
    sys,
    time,
)  # noqa: F401  # noqa: F401  # noqa: F401


@dataclass(slots=True)
class OutputBuffer:
    """A bounded buffer that keeps the tail of a session's output.

    The buffer drops the oldest bytes once it reaches its cap, so a session
    that prints more than the cap keeps the most recent output and reports
    how many bytes were lost.
    """

    #: The largest number of bytes the buffer keeps.
    max_bytes: int = DEFAULT_MAX_BUFFER_BYTES
    #: The number of bytes dropped because the buffer reached its cap.
    dropped_bytes: int = 0
    _chunks: deque[bytes] = field(default_factory=deque, init=False, repr=False)
    _size: int = field(default=0, init=False, repr=False)

    def append(self, data: bytes) -> None:
        """Add output to the buffer.

        Args:
            data: The bytes the child produced.
        """
        if not data:
            return
        self._chunks.append(data)
        self._size += len(data)
        while self._size > self.max_bytes and self._chunks:
            oldest = self._chunks[0]
            excess = self._size - self.max_bytes
            if len(oldest) <= excess:
                self._chunks.popleft()
                self._size -= len(oldest)
                self.dropped_bytes += len(oldest)
            else:
                self._chunks[0] = oldest[excess:]
                self._size -= excess
                self.dropped_bytes += excess

    def read(self, max_bytes: int) -> str:
        """Return and remove the oldest buffered output.

        Args:
            max_bytes: The largest number of bytes to return.

        Returns:
            The decoded output.
        """
        if max_bytes <= 0:
            return ""
        taken = bytearray()
        while self._chunks and len(taken) < max_bytes:
            chunk = self._chunks[0]
            room = max_bytes - len(taken)
            if len(chunk) <= room:
                taken.extend(chunk)
                self._chunks.popleft()
                self._size -= len(chunk)
            else:
                taken.extend(chunk[:room])
                self._chunks[0] = chunk[room:]
                self._size -= room
        return taken.decode("utf-8", errors="replace")

    def peek(self, max_bytes: int) -> str:
        """Return the oldest buffered output without removing it.

        Args:
            max_bytes: The largest number of bytes to return.

        Returns:
            The decoded output.
        """
        if max_bytes <= 0:
            return ""
        data = bytearray()
        for chunk in self._chunks:
            if len(data) >= max_bytes:
                break
            data.extend(chunk[: max_bytes - len(data)])
        return data.decode("utf-8", errors="replace")

    @property
    def pending_bytes(self) -> int:
        """Return the number of buffered bytes that are not read yet."""
        return self._size


@dataclass(slots=True)
class ManagedProcess:
    """One child process a terminal session drives.

    The process owns a bounded buffer of what the child printed and a reader
    task that keeps that buffer current.  A read never blocks the event loop:
    the reader task awaits the pipe and fills the buffer, and a read only
    takes bytes the buffer already holds.
    """

    #: The argument vector the child was started with.
    argv: list[str]
    #: The shell kind the child runs.
    shell: ShellKind
    #: The directory the child starts in.
    cwd: Path
    #: The running child process.
    process: Any
    #: Whether the child runs behind a pseudo-terminal.
    pty: bool
    #: The bounded buffer of the child's output.
    buffer: OutputBuffer = field(default_factory=OutputBuffer)
    #: The idle time after which the session is swept.
    idle_timeout_seconds: float = DEFAULT_IDLE_TIMEOUT_SECONDS
    #: The monotonic deadline after which the session is swept.
    idle_deadline: float = field(default_factory=time.monotonic)
    #: The wall-clock time of the session's last use.
    last_used_at: datetime = field(default_factory=lambda: datetime.now(UTC))
    #: The number of bytes the child has produced since it started.
    produced_bytes: int = 0
    #: The monotonic time of the child's most recent output.
    last_output_at: float = field(default_factory=time.monotonic)
    _reader: asyncio.StreamReader | None = field(default=None, init=False, repr=False)
    _read_transport: asyncio.ReadTransport | None = field(default=None, init=False, repr=False)
    _master_fd: int | None = field(default=None, init=False, repr=False)
    _pending: bytearray = field(default_factory=bytearray, init=False, repr=False)
    _writer_registered: bool = field(default=False, init=False, repr=False)
    _task: asyncio.Task[None] | None = field(default=None, init=False, repr=False)
    _loop: asyncio.AbstractEventLoop | None = field(default=None, init=False, repr=False)
    _closed: bool = field(default=False, init=False, repr=False)
    containment_range: Any = field(default=None, init=False, repr=False)
    _windows_pty: Any = field(default=None, init=False, repr=False)
    _subscribers: set[asyncio.Queue[bytes | None]] = field(
        default_factory=set, init=False, repr=False
    )

    @classmethod
    async def start(
        cls,
        *,
        argv: Sequence[str],
        shell: ShellKind,
        cwd: Path,
        env: Mapping[str, str],
        max_buffer_bytes: int = DEFAULT_MAX_BUFFER_BYTES,
        idle_timeout_seconds: float = DEFAULT_IDLE_TIMEOUT_SECONDS,
        rows: int = 40,
        columns: int = 160,
    ) -> ManagedProcess:
        """Start one child process and begin collecting its output.

        On POSIX the child runs behind a pseudo-terminal. On Windows it uses
        pywinpty inside a helper process that is assigned to its Windows Job
        before the helper or the PTY child can execute.

        Args:
            argv: The argument vector to start.
            shell: The shell kind the child runs.
            cwd: The directory the child starts in.
            env: The environment the child receives.
            max_buffer_bytes: The largest output the session keeps.
            idle_timeout_seconds: The idle time after which the session is
                swept.

        Returns:
            The running process with its reader task started.
        """
        if sys.platform == "win32":
            try:
                windows_pty = await _WindowsPtyHost.spawn(
                    argv=argv,
                    cwd=str(cwd),
                    env=env,
                    rows=rows,
                    columns=columns,
                )
                process = _WindowsPtyProcess(windows_pty)
                containment_range = windows_pty.handle.containment_range
            except Exception as exc:  # noqa: BLE001 - fail closed when native PTY setup fails
                raise ShellUnavailableError(
                    "A Windows PTY could not be started or assigned to process containment."
                ) from exc
            managed = cls(
                argv=list(argv),
                shell=shell,  # nosec B604 -- shell is a validated ShellKind, not a shell=True flag.
                cwd=cwd,
                process=process,
                pty=True,
                buffer=OutputBuffer(max_bytes=max_buffer_bytes),
                idle_timeout_seconds=idle_timeout_seconds,
            )
            managed._windows_pty = windows_pty
            managed.containment_range = containment_range
        else:
            managed = await cls._start_pty(
                argv=argv,
                shell=shell,  # nosec B604 -- shell is a validated ShellKind, not a shell=True flag.
                cwd=cwd,
                env=env,
                max_buffer_bytes=max_buffer_bytes,
                idle_timeout_seconds=idle_timeout_seconds,
                rows=rows,
                columns=columns,
            )
        managed._loop = asyncio.get_running_loop()
        if os.name == "posix" and sys.platform != "win32":
            try:
                from app.deepspace.services.sandbox.native_containment import (
                    get_containment_manager,
                )

                managed.containment_range = get_containment_manager().track_process_group(
                    managed.process.pid
                )
            except Exception:  # noqa: BLE001 - the PTY's process group still supports teardown
                logger.warning("Could not register terminal for host-exit cleanup", exc_info=True)
        managed.touch()
        managed._task = asyncio.create_task(managed._drain())
        return managed

    @classmethod
    async def _start_pty(
        cls,
        *,
        argv: Sequence[str],
        shell: ShellKind,
        cwd: Path,
        env: Mapping[str, str],
        max_buffer_bytes: int,
        idle_timeout_seconds: float,
        rows: int,
        columns: int,
    ) -> ManagedProcess:
        """Start one child behind a pseudo-terminal.

        Args:
            argv: The argument vector to start.
            shell: The shell kind the child runs.
            cwd: The directory the child starts in.
            env: The environment the child receives.
            max_buffer_bytes: The largest output the session keeps.
            idle_timeout_seconds: The idle time after which the session is
                swept.

        Returns:
            The running process with its reader connected.
        """
        master_fd, slave_fd = _open_pty()
        try:
            _set_pty_size(slave_fd, rows=rows, columns=columns)
            process = await asyncio.create_subprocess_exec(
                *argv,
                stdin=slave_fd,
                stdout=slave_fd,
                stderr=slave_fd,
                cwd=str(cwd),
                env=dict(env),
                start_new_session=True,
            )
        except BaseException:
            os.close(master_fd)
            os.close(slave_fd)
            raise
        os.close(slave_fd)
        reader, transport = await _connect_reader(master_fd)
        managed = cls(
            argv=list(argv),
            shell=shell,  # nosec B604 -- shell is a validated ShellKind, not a shell=True flag.
            cwd=cwd,
            process=process,
            pty=True,
            buffer=OutputBuffer(max_bytes=max_buffer_bytes),
            idle_timeout_seconds=idle_timeout_seconds,
        )
        managed._reader = reader
        managed._read_transport = transport
        managed._master_fd = master_fd
        return managed

    @property
    def is_alive(self) -> bool:
        """Report whether the child is still running."""
        return not self._closed and self.process.returncode is None

    @property
    def is_running(self) -> bool:
        """Report whether the child's process is still running.

        Unlike :attr:`is_alive`, this stays true while the session is being
        closed, so the teardown can still signal a child that is on its way
        out.
        """
        return self.process.returncode is None

    @property
    def pending_bytes(self) -> int:
        """Return the number of buffered bytes that are not read yet."""
        return self.buffer.pending_bytes

    def touch(self) -> None:
        """Extend the idle deadline and record the time of this use."""
        self.idle_deadline = time.monotonic() + self.idle_timeout_seconds
        self.last_used_at = datetime.now(UTC)

    def read(self, max_bytes: int) -> str:
        """Return and remove the oldest buffered output.

        Args:
            max_bytes: The largest number of bytes to return.

        Returns:
            The decoded output.
        """
        return self.buffer.read(max_bytes)

    def peek(self, max_bytes: int) -> str:
        """Return the oldest buffered output without removing it.

        Args:
            max_bytes: The largest number of bytes to return.

        Returns:
            The decoded output.
        """
        return self.buffer.peek(max_bytes)

    def subscribe(self) -> asyncio.Queue[bytes | None]:
        """Subscribe to output produced after this call.

        Returns:
            A queue containing raw PTY output.  ``None`` marks end of output.
        """
        queue: asyncio.Queue[bytes | None] = asyncio.Queue()
        self._subscribers.add(queue)
        return queue

    def unsubscribe(self, queue: asyncio.Queue[bytes | None]) -> None:
        """Stop sending output to one terminal stream.

        Args:
            queue: The queue returned by :meth:`subscribe`.
        """
        self._subscribers.discard(queue)

    def resize(self, *, columns: int, rows: int) -> None:
        """Set the terminal window size seen by the child process.

        Args:
            columns: The number of terminal columns.
            rows: The number of terminal rows.

        Raises:
            TerminalError: When the dimensions are invalid or the host cannot
                resize this session's terminal.
        """
        if not 1 <= columns <= 500 or not 1 <= rows <= 500:
            raise TerminalError("Terminal dimensions must be between 1 and 500.")
        if not self.pty or self._master_fd is None:
            if self._windows_pty is not None:
                self._windows_pty.setwinsize(rows, columns)
            return
        import fcntl  # noqa: PLC0415 - POSIX terminal support is optional.
        import struct  # noqa: PLC0415 - POSIX terminal support is optional.
        import termios  # noqa: PLC0415 - POSIX terminal support is optional.

        try:
            fcntl.ioctl(
                self._master_fd,
                termios.TIOCSWINSZ,
                struct.pack("HHHH", rows, columns, 0, 0),
            )
        except OSError as exc:
            raise TerminalError("This terminal session could not be resized.") from exc

    async def write(self, data: str) -> int:
        """Send input to the child.

        Args:
            data: The text to send.

        Returns:
            The number of bytes sent.  A child that has already exited
            receives nothing, so the write reports no bytes.
        """
        if not self.is_running:
            return 0
        payload = data.encode("utf-8")
        if self._windows_pty is not None:
            try:
                await self._windows_pty.write_async(payload.decode("utf-8", errors="replace"))
            except (EOFError, OSError) as exc:
                raise TerminalError("This terminal session's input stream is closed.") from exc
            return len(payload)
        if self.pty and self._master_fd is not None:
            self._pending.extend(payload)
            self._flush_pending()
            if self._pending and not self._writer_registered and self._loop is not None:
                self._loop.add_writer(self._master_fd, self._flush_pending)
                self._writer_registered = True
            return len(payload)
        stream = self.process.stdin
        if stream is None:
            raise TerminalError("This terminal session has no input stream.")
        try:
            stream.write(payload)
            await stream.drain()
        except (BrokenPipeError, ConnectionResetError) as exc:
            raise TerminalError("This terminal session's input stream is closed.") from exc
        return len(payload)

    def waits_for_input(self) -> bool:
        """Report whether the session is blocked waiting for input.

        A process that waits for terminal input blocks in a system call that
        watches its standard input.  The kernel publishes that call in
        ``/proc/<pid>/syscall`` on the hosts that record it, and the
        descriptors the call watches are readable from the process's memory.
        A host that does not record the call cannot answer the question, and
        the session then reports no exact wait.

        The session's shell and the commands it runs are inspected, so a
        program that reads the terminal - a pager, a REPL - is recognized as
        well as the shell that waits for a command line.

        Returns:
            True when the session is waiting for input.
        """
        if os.name != "posix":
            return False
        pids = [self.process.pid, *_child_pids(self.process.pid)]
        return any(_waits_for_stdin(pid) for pid in pids)

    def foreground_pgid(self) -> int:
        """Return the process group the session's terminal gives the foreground.

        A shell with job control runs every command in a process group of its
        own, and the terminal names that group as its foreground group.  The
        signal therefore reaches the command that runs and not only the shell
        that started it.  A session without job control keeps every command
        in the group the child was started in.

        Returns:
            The foreground process group, or 0 when the host reports none.
        """
        group = _terminal_foreground_pgid(self.process.pid)
        if group is not None and group > 0:
            return group
        try:
            return os.getpgid(self.process.pid)
        except (ProcessLookupError, OSError):
            return 0

    def signal(self, sig: int) -> bool:
        """Send a signal to the session's foreground process group.

        Args:
            sig: The signal to send.

        Returns:
            True when the signal reached the process group.
        """
        if not self.is_running:
            return False
        if self._windows_pty is not None:
            self.process.send_signal(sig)
            return True
        if os.name == "posix":
            group = self.foreground_pgid()
            if group <= 0:
                return False
            try:
                os.killpg(group, sig)
            except (ProcessLookupError, PermissionError, OSError):
                return False
            return True
        try:
            self.process.send_signal(sig)
        except (ProcessLookupError, OSError, ValueError):
            return False
        return True

    def _signal_group(self, sig: int) -> bool:
        """Send a signal to the group the child was started in.

        The teardown ends the whole session, so it reaches the shell and
        every command the shell runs, not only the foreground group.

        Args:
            sig: The signal to send.

        Returns:
            True when the signal reached the process group.
        """
        if self._windows_pty is not None:
            self.process.send_signal(sig)
            return True
        if os.name == "posix":
            try:
                os.killpg(os.getpgid(self.process.pid), sig)
            except (ProcessLookupError, PermissionError, OSError):
                return False
            return True
        try:
            self.process.send_signal(sig)
        except (ProcessLookupError, OSError, ValueError):
            return False
        return True

    def _flush_pending(self) -> None:
        """Write the pending input to the pseudo-terminal."""
        master_fd = self._master_fd
        if master_fd is None:
            return
        while self._pending:
            try:
                written = os.write(master_fd, self._pending)
            except BlockingIOError:
                return
            except OSError:
                self._pending.clear()
                break
            del self._pending[:written]
        if not self._pending and self._writer_registered and self._loop is not None:
            self._loop.remove_writer(master_fd)
            self._writer_registered = False

    async def _read_chunk(self) -> bytes:
        """Read the next chunk of output from the child.

        Returns:
            The bytes the child produced, or an empty result at end of output.
        """
        if self._reader is not None:
            return await self._reader.read(65_536)
        if self._windows_pty is not None and self._loop is not None:
            try:
                return cast(bytes, await self._windows_pty.read(65_536))
            except (ConnectionResetError, OSError):
                return b""
        stream = self.process.stdout
        if stream is None:
            return b""
        return cast(bytes, await stream.read(65_536))

    async def _drain(self) -> None:
        """Keep the buffer filled with what the child prints."""
        try:
            while True:
                chunk = await self._read_chunk()
                if not chunk:
                    return
                self.buffer.append(chunk)
                self.produced_bytes += len(chunk)
                self.last_output_at = time.monotonic()
                for queue in tuple(self._subscribers):
                    queue.put_nowait(chunk)
        except (OSError, EOFError):
            # A pseudo-terminal reports end of output as a read error once the
            # child has gone; the session keeps the output collected so far.
            return
        finally:
            self._mark_containment_stopped_if_reaped()
            for queue in tuple(self._subscribers):
                queue.put_nowait(None)

    def _mark_containment_stopped_if_reaped(self) -> None:
        """Release the host-exit range only after the process has been reaped."""
        if self.process.returncode is not None and self.containment_range is not None:
            self.containment_range.mark_stopped()

    async def _terminate(self) -> None:
        """Stop the child and wait for it to exit."""
        if self.process.returncode is not None:
            self._mark_containment_stopped_if_reaped()
            return
        self._signal_group(signal.SIGTERM)
        try:
            await asyncio.wait_for(self.process.wait(), timeout=2.0)
            self._mark_containment_stopped_if_reaped()
            return
        except TimeoutError:
            pass
        self._signal_group(getattr(signal, "SIGKILL", signal.SIGTERM))
        try:
            await asyncio.wait_for(self.process.wait(), timeout=2.0)
        except TimeoutError:
            return
        self._mark_containment_stopped_if_reaped()

    async def close(self) -> None:
        """End the child and release the session's resources."""
        if self._closed:
            return
        self._closed = True
        if self._master_fd is not None and self._loop is not None and self._writer_registered:
            self._loop.remove_writer(self._master_fd)
            self._writer_registered = False
        self._pending.clear()
        if self._task is not None:
            self._task.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await self._task
            self._task = None
        await self._terminate()
        if self._read_transport is not None:
            self._read_transport.close()
            self._read_transport = None
        self._reader = None
        self._master_fd = None
        if self._windows_pty is not None:
            with contextlib.suppress(Exception):
                await self._windows_pty.close(force=True)
            self._windows_pty = None
        self._subscribers.clear()

    def status(self) -> dict[str, Any]:
        """Return the native backend's safe, inspectable process state."""
        return {
            "pid": self.process.pid,
            "alive": self.is_alive,
            "pty": self.pty,
            "produced_bytes": self.produced_bytes,
            "pending_bytes": self.pending_bytes,
        }


class NativeTerminalBackend(TerminalBackend):
    """Default backend that starts a managed native shell process."""

    async def spawn(self, spec: TerminalBackendSpawnSpec) -> TerminalBackendSession:
        if not spec.argv:
            raise TerminalError("A terminal backend spawn needs an argument vector.")
        if spec.cwd is None:
            raise TerminalError("A terminal backend spawn needs a working directory.")
        if not 1 <= spec.rows <= 500 or not 1 <= spec.cols <= 500:
            raise TerminalError("Terminal dimensions must be between 1 and 500.")
        return cast(
            TerminalBackendSession,
            await ManagedProcess.start(
                argv=spec.argv,
                shell=cast(ShellKind, spec.shell),
                cwd=Path(spec.cwd),
                env=spec.env or {},
                max_buffer_bytes=spec.max_buffer_bytes,
                idle_timeout_seconds=spec.idle_timeout_seconds,
                rows=spec.rows,
                columns=spec.cols,
            ),
        )
