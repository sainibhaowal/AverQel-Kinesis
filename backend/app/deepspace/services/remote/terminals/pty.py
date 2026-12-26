from __future__ import annotations

from .shared import (
    Any,
    Mapping,
    Path,
    Sequence,
    ShellUnavailableError,
    asyncio,
    json,
    os,
    signal,
    struct,
    sys,
)  # noqa: F401  # noqa: F401  # noqa: F401


class _WindowsPtyProcess:
    """Async-compatible process view for a job-contained PTY host."""

    def __init__(self, pty_process: Any) -> None:
        self.pty_process = pty_process
        self.pid = int(pty_process.pid)
        self.stdin = None
        self.stdout = None
        self._returncode: int | None = None

    @property
    def returncode(self) -> int | None:
        host_returncode = self.pty_process.process.returncode
        if self._returncode is None and host_returncode is not None:
            status = self.pty_process.exitstatus
            self._returncode = int(status) if status is not None else int(host_returncode)
        return self._returncode

    async def wait(self) -> int:
        while self.returncode is None:
            await asyncio.sleep(0.05)
        return self.returncode

    def terminate(self) -> None:
        self.pty_process.terminate(force=False)

    def kill(self) -> None:
        self.pty_process.terminate(force=True)

    def send_signal(self, sig: int) -> None:
        if sig == getattr(signal, "SIGINT", 2):
            self.pty_process.sendintr()
        elif sig == getattr(signal, "SIGTERM", 15):
            self.pty_process.terminate(force=False)
        else:
            self.kill()


class _WindowsPtyHost:
    """Framed control and output channel to a Job-contained pywinpty host."""

    _HEADER = struct.Struct("!BI")
    _READY = 1
    _OUTPUT = 2
    _EXIT = 3
    _ERROR = 4
    _MAX_FRAME_BYTES = 65_536

    def __init__(self, handle: Any) -> None:
        self.handle = handle
        self.process = handle.process
        self.pid = 0
        self.exitstatus: int | None = None
        self._pending = bytearray()
        self._closed = False

    @classmethod
    async def spawn(
        cls,
        *,
        argv: Sequence[str],
        cwd: Path,
        env: Mapping[str, str],
        rows: int,
        columns: int,
    ) -> _WindowsPtyHost:
        from app.deepspace.services.sandbox.subprocess_stdio import (
            SubprocessStdio,
            spawn_with_stdio,
        )

        package_root = Path(__file__).resolve().parents[5]
        inherited_pythonpath = os.environ.get("PYTHONPATH", "")
        helper_env = dict(env)
        python_paths = [str(package_root)]
        if inherited_pythonpath:
            python_paths.append(inherited_pythonpath)
        helper_env["PYTHONPATH"] = os.pathsep.join(python_paths)
        handle = await spawn_with_stdio(
            [
                sys.executable,
                "-m",
                "app.deepspace.services.sandbox.windows_pty_host",
            ],
            cwd=str(cwd),
            env=helper_env,
            stdio=SubprocessStdio(stdin="pipe", stdout="pipe", stderr="ignore"),
        )
        host = cls(handle)
        writer = handle.stdin
        if writer is None or handle.stdout is None:
            await handle.terminate_and_wait()
            raise ShellUnavailableError("The contained Windows PTY host has no control streams.")
        request = {
            "op": "start",
            "argv": list(argv),
            "cwd": str(cwd),
            "env": dict(env),
            "rows": rows,
            "columns": columns,
        }
        try:
            writer.write((json.dumps(request, separators=(",", ":")) + "\n").encode())
            await writer.drain()
            kind, payload = await host._read_frame()
            if kind == cls._ERROR:
                detail = payload.decode("utf-8", errors="replace")
                await handle.terminate_and_wait()
                raise ShellUnavailableError(f"A Windows PTY could not start: {detail}")
            if kind != cls._READY or len(payload) != 4:
                await handle.terminate_and_wait()
                raise ShellUnavailableError(
                    "The contained Windows PTY returned an invalid startup frame."
                )
            host.pid = struct.unpack("!I", payload)[0]
            if host.pid <= 0:
                await handle.terminate_and_wait()
                raise ShellUnavailableError(
                    "The contained Windows PTY returned an invalid process id."
                )
            return host
        except BaseException:
            if handle.process.returncode is None:
                await handle.terminate_and_wait()
            raise

    async def _read_frame(self) -> tuple[int, bytes]:
        reader = self.handle.stdout
        if reader is None:
            raise ShellUnavailableError("The contained Windows PTY output stream is closed.")
        try:
            header = await reader.readexactly(self._HEADER.size)
            kind, length = self._HEADER.unpack(header)
            if length > self._MAX_FRAME_BYTES:
                raise ShellUnavailableError("The contained Windows PTY sent an oversized frame.")
            return kind, await reader.readexactly(length)
        except asyncio.IncompleteReadError as exc:
            raise ShellUnavailableError("The contained Windows PTY exited unexpectedly.") from exc

    async def read(self, max_bytes: int) -> bytes:
        if self._pending:
            result = bytes(self._pending[:max_bytes])
            del self._pending[:max_bytes]
            return result
        while self.exitstatus is None:
            kind, payload = await self._read_frame()
            if kind == self._OUTPUT:
                if len(payload) <= max_bytes:
                    return payload
                self._pending.extend(payload[max_bytes:])
                return payload[:max_bytes]
            if kind == self._EXIT and len(payload) == 4:
                self.exitstatus = struct.unpack("!i", payload)[0]
                return b""
            if kind == self._ERROR:
                self.exitstatus = 1
                raise ShellUnavailableError(payload.decode("utf-8", errors="replace"))
            raise ShellUnavailableError("The contained Windows PTY sent an invalid output frame.")
        return b""

    async def _send(self, request: dict[str, Any]) -> None:
        writer = self.handle.stdin
        if self._closed or writer is None or writer.is_closing():
            raise OSError("The Windows PTY control stream is closed.")
        payload = (json.dumps(request, separators=(",", ":")) + "\n").encode("utf-8")
        if len(payload) > self._MAX_FRAME_BYTES:
            raise ValueError("The Windows PTY control message is too large.")
        writer.write(payload)
        await writer.drain()

    def _send_nowait(self, request: dict[str, Any]) -> None:
        writer = self.handle.stdin
        if self._closed or writer is None or writer.is_closing():
            return
        payload = (json.dumps(request, separators=(",", ":")) + "\n").encode("utf-8")
        if len(payload) > self._MAX_FRAME_BYTES:
            return
        writer.write(payload)

    async def write_async(self, text: str) -> int:
        await self._send({"op": "write", "text": text})
        return len(text.encode("utf-8"))

    def setwinsize(self, rows: int, columns: int) -> None:
        self._send_nowait({"op": "resize", "rows": rows, "columns": columns})

    def sendintr(self) -> None:
        self._send_nowait({"op": "interrupt"})

    def isalive(self) -> bool:
        return self.exitstatus is None and self.process.returncode is None

    def terminate(self, force: bool = False) -> None:
        if force:
            containment_range = self.handle.containment_range
            if containment_range is not None:
                containment_range.signal("KILL")
            else:
                self.process.kill()
            return
        self._send_nowait({"op": "terminate", "force": False})

    async def close(self, force: bool = True) -> None:
        if self._closed:
            return
        self._closed = True
        writer = self.handle.stdin
        if writer is not None and not writer.is_closing():
            writer.close()
        if self.process.returncode is None:
            containment_range = self.handle.containment_range
            if containment_range is not None:
                containment_range.signal("KILL" if force else "TERM")
            else:
                self.process.kill()
        await self.handle.wait()
