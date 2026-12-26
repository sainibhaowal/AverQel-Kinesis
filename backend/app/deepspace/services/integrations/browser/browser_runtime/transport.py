from __future__ import annotations

from .shared import (
    _LIVE_PROCESSES,
    _PLAYWRIGHT_SERVER_SCRIPT,
    DEFAULT_LAUNCH_TIMEOUT_SECONDS,
    MAX_MESSAGE_BYTES,
    UTC,
    Any,
    BrowserProtocolError,
    BrowserUnavailableError,
    Mapping,
    Path,
    SubprocessCollect,
    SubprocessStdio,
    _browser_profile_dir,
    _read_browser_endpoint,
    _wait_for_devtools_port,
    asyncio,
    build_browser_environment,
    contextlib,
    dataclass,
    datetime,
    field,
    json,
    lazy_import,
    os,
    secrets,
    shutil,
    signal,
    spawn_with_stdio,
    time,
    urlparse,
    uuid,
)  # noqa: F401  # noqa: F401  # noqa: F401


@dataclass(slots=True)
class ManagedPlaywrightServer:
    """A Playwright browser server launched inside shared OS containment."""

    handle: Any
    endpoint: str
    _closed: bool = False

    @classmethod
    async def start(
        cls,
        *,
        browser_type: str,
        launch_options: Mapping[str, Any],
        environment: Mapping[str, str],
        timeout_seconds: float = DEFAULT_LAUNCH_TIMEOUT_SECONDS,
    ) -> ManagedPlaywrightServer:
        """Start the browser engine under the shared process-group/Job owner."""
        try:
            from playwright._impl._driver import compute_driver_executable

            node, cli_path = compute_driver_executable()
        except (ImportError, OSError) as exc:
            raise BrowserUnavailableError(
                "The Playwright runtime is unavailable on this host."
            ) from exc

        package_path = str(Path(cli_path).resolve().parent)
        ws_path = secrets.token_urlsafe(32)
        options = {
            **dict(launch_options),
            "host": "127.0.0.1",
            "port": 0,
            "wsPath": ws_path,
            "timeout": max(1, int(timeout_seconds * 1000)),
        }
        request = (
            json.dumps(
                {"browser_type": browser_type, "options": options}, separators=(",", ":")
            ).encode("utf-8")
            + b"\n"
        )
        from app.deepspace.services.sandbox.subprocess_stdio import spawn_with_stdio

        handle = await spawn_with_stdio(
            [node, "-e", _PLAYWRIGHT_SERVER_SCRIPT, package_path],
            parent_environment=dict(environment),
            stdio=SubprocessStdio(
                stdin="pipe",
                stdout="pipe",
                stderr=SubprocessCollect(max_bytes=65_536),
            ),
            grace_ms=1000,
        )
        writer = handle.stdin
        reader = handle.stdout
        if writer is None or reader is None:
            await handle.terminate_and_wait()
            raise BrowserUnavailableError("The contained Playwright server has no control streams.")
        try:
            writer.write(request)
            await writer.drain()
            line = await asyncio.wait_for(reader.readline(), timeout=timeout_seconds)
            if not line or len(line) > 16_384:
                raise BrowserUnavailableError(
                    "The contained Playwright server returned no endpoint."
                )
            response = json.loads(line)
            if not isinstance(response, dict):
                raise BrowserUnavailableError(
                    "The contained Playwright server returned an invalid response."
                )
            if "error" in response:
                message = str(response["error"]).replace("\n", " ")[:500]
                raise BrowserUnavailableError(f"The browser could not start: {message}")
            endpoint = response.get("endpoint")
            parsed = urlparse(endpoint) if isinstance(endpoint, str) else None
            expected_path = f"/{ws_path}"
            if (
                parsed is None
                or parsed.scheme != "ws"
                or parsed.hostname not in {"127.0.0.1", "localhost", "::1"}
                or parsed.port is None
                or parsed.path.rstrip("/") != expected_path
                or parsed.username is not None
                or parsed.password is not None
            ):
                raise BrowserUnavailableError(
                    "The contained Playwright server returned an unsafe endpoint."
                )
            if handle.process.returncode is not None:
                raise BrowserUnavailableError(
                    "The contained Playwright server exited during startup."
                )
            if not isinstance(endpoint, str):
                raise BrowserUnavailableError(
                    "The contained Playwright server did not return an endpoint."
                )
            return cls(handle=handle, endpoint=endpoint)
        except BaseException:
            if writer is not None and not writer.is_closing():
                writer.close()
            if handle.process.returncode is None:
                with contextlib.suppress(Exception):
                    await handle.terminate_and_wait()
            raise

    async def close(self) -> None:
        """Ask Playwright to close its browser, then enforce process cleanup."""
        if self._closed:
            return
        self._closed = True
        writer = self.handle.stdin
        if writer is not None and not writer.is_closing():
            writer.close()
        try:
            await asyncio.wait_for(self.handle.wait(), timeout=5.0)
        except TimeoutError:
            await self.handle.terminate_and_wait()


class DevToolsConnection:
    """The DevTools protocol connection to one browser process.

    The connection carries commands and their answers.  Every command carries
    an identifier, and the reader task hands each answer to the caller that
    waits for it.
    """

    def __init__(self, socket: Any) -> None:
        """Create a connection over an open socket.

        Args:
            socket: The open websocket to the browser.
        """
        self._socket = socket
        self._pending: dict[int, asyncio.Future[dict[str, Any]]] = {}
        self._next_id = 0
        self._lock = asyncio.Lock()
        self._closed = False
        self._reader: asyncio.Task[None] | None = None

    @classmethod
    async def connect(cls, url: str, *, timeout_seconds: float = 20.0) -> DevToolsConnection:
        """Open a connection to a browser's debugging endpoint.

        Args:
            url: The websocket URL the browser published.
            timeout_seconds: The time the connection may take to open.

        Returns:
            The open connection.

        Raises:
            BrowserProtocolError: When the websocket client is not installed
                or the connection cannot be opened.
        """
        try:
            client = lazy_import("websockets.asyncio.client")
        except ImportError as exc:
            raise BrowserProtocolError(
                "The browser runtime needs the 'websockets' package to speak the DevTools protocol."
            ) from exc
        try:
            socket = await client.connect(
                url,
                proxy=None,
                max_size=MAX_MESSAGE_BYTES,
                open_timeout=timeout_seconds,
            )
        except Exception as exc:
            raise BrowserProtocolError(
                "The browser's debugging endpoint refused the connection."
            ) from exc
        connection = cls(socket)
        connection._reader = asyncio.create_task(connection._read())
        return connection

    async def send(
        self,
        method: str,
        params: Mapping[str, Any] | None = None,
        *,
        session_id: str | None = None,
        timeout_seconds: float = 30.0,
    ) -> dict[str, Any]:
        """Send one command and wait for its answer.

        Args:
            method: The DevTools method to call.
            params: The command's parameters.
            session_id: The attached session the command belongs to, when the
                command is addressed to a page.
            timeout_seconds: The time the answer may take.

        Returns:
            The answer's result.

        Raises:
            BrowserProtocolError: When the browser refuses the command or does
                not answer it in time.
        """
        if self._closed:
            raise BrowserProtocolError("The browser connection is closed.")
        loop = asyncio.get_running_loop()
        async with self._lock:
            self._next_id += 1
            message_id = self._next_id
            future: asyncio.Future[dict[str, Any]] = loop.create_future()
            self._pending[message_id] = future
            message: dict[str, Any] = {
                "id": message_id,
                "method": method,
                "params": dict(params or {}),
            }
            if session_id:
                message["sessionId"] = session_id
            try:
                await self._socket.send(json.dumps(message))
            except Exception as exc:
                self._pending.pop(message_id, None)
                raise BrowserProtocolError(
                    f"The browser connection failed while sending {method}."
                ) from exc
        try:
            return await asyncio.wait_for(future, timeout_seconds)
        except TimeoutError as exc:
            self._pending.pop(message_id, None)
            raise BrowserProtocolError(f"The browser did not answer {method}.") from exc

    async def close(self) -> None:
        """Close the connection and release its reader."""
        if self._closed:
            return
        self._closed = True
        if self._reader is not None:
            self._reader.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await self._reader
            self._reader = None
        with contextlib.suppress(Exception):
            await self._socket.close()
        self._fail_pending()

    async def _read(self) -> None:
        """Hand every answer to the caller that waits for it."""
        try:
            async for raw in self._socket:
                self._dispatch(raw)
        except Exception:
            # A closed socket ends the reader; the pending calls are failed
            # with the reason below.
            pass
        finally:
            self._fail_pending()

    def _dispatch(self, raw: str | bytes) -> None:
        """Route one message to the caller that waits for it.

        Args:
            raw: The message the browser sent.
        """
        try:
            message = json.loads(raw)
        except (TypeError, ValueError):
            return
        if not isinstance(message, dict):
            return
        message_id = message.get("id")
        if not isinstance(message_id, int):
            return
        future = self._pending.pop(message_id, None)
        if future is None or future.done():
            return
        error = message.get("error")
        if isinstance(error, dict):
            detail = str(error.get("message") or "the browser refused the command")
            future.set_exception(
                BrowserProtocolError(f"The browser refused the command: {detail}.")
            )
            return
        result = message.get("result")
        future.set_result(result if isinstance(result, dict) else {})

    def _fail_pending(self) -> None:
        """Fail every command that is still waiting for an answer."""
        for future in list(self._pending.values()):
            if not future.done():
                future.set_exception(
                    BrowserProtocolError("The browser closed the connection before it answered.")
                )
        self._pending.clear()


@dataclass(slots=True, eq=False)
class BrowserProcess:
    """The Chromium process the deployment's browser sessions share."""

    #: The browser binary the process runs.
    executable: str
    #: The running browser process.
    process: asyncio.subprocess.Process
    #: The directory the browser keeps its profile in.
    user_data_dir: Path
    #: The port the browser's DevTools endpoint listens on.
    port: int
    #: The connection to the browser's DevTools endpoint.
    connection: DevToolsConnection

    @classmethod
    async def start(
        cls,
        *,
        executable: str,
        launch_timeout_seconds: float = DEFAULT_LAUNCH_TIMEOUT_SECONDS,
        mode: str = "workspace-write",
    ) -> BrowserProcess:
        """Start one browser and connect to its DevTools endpoint.

        The browser is started with a debugging port the operating system
        chooses, and the port it chose is read from the profile directory.

        Args:
            executable: The browser binary to run.
            launch_timeout_seconds: The time the browser may take to open its
                debugging port.
            mode: The deployment's containment mode, reported to the browser.

        Returns:
            The running browser and its connection.

        Raises:
            BrowserUnavailableError: When the browser ends before it opens
                its debugging port, or does not open it in time.
            BrowserProtocolError: When the DevTools endpoint cannot be reached.
        """
        user_data_dir = _browser_profile_dir()
        environment = build_browser_environment(user_data_dir, mode=mode)
        argv = [
            executable,
            "--headless=new",
            "--no-sandbox",
            "--disable-gpu",
            "--disable-dev-shm-usage",
            "--no-first-run",
            "--no-default-browser-check",
            "--remote-debugging-port=0",
            f"--user-data-dir={user_data_dir}",
        ]
        try:
            process_handle = await spawn_with_stdio(
                argv,
                parent_environment=environment,
                stdio=SubprocessStdio(stdin="ignore", stdout="ignore", stderr="ignore"),
            )
            process = process_handle.process
        except OSError as exc:
            shutil.rmtree(user_data_dir, ignore_errors=True)
            raise BrowserUnavailableError(
                f"The browser at {executable} could not be started on this host."
            ) from exc
        port = await _wait_for_devtools_port(process, user_data_dir, launch_timeout_seconds)
        endpoint = await _read_browser_endpoint(port)
        connection = await DevToolsConnection.connect(endpoint)
        browser = cls(
            executable=executable,
            process=process,
            user_data_dir=user_data_dir,
            port=port,
            connection=connection,
        )
        _LIVE_PROCESSES.add(browser)
        return browser

    def terminate(self) -> None:
        """Stop the browser and every process it started."""
        if self.process.returncode is not None:
            return
        try:
            os.killpg(os.getpgid(self.process.pid), signal.SIGTERM)
        except (ProcessLookupError, PermissionError, OSError):
            with contextlib.suppress(ProcessLookupError, OSError):
                self.process.terminate()

    async def close(self) -> None:
        """Close the connection and stop the browser."""
        _LIVE_PROCESSES.discard(self)
        await self.connection.close()
        self.terminate()
        try:
            await asyncio.wait_for(self.process.wait(), timeout=5.0)
        except TimeoutError:
            pass
        if self.process.returncode is None:
            with contextlib.suppress(ProcessLookupError, PermissionError, OSError):
                os.killpg(os.getpgid(self.process.pid), signal.SIGKILL)
            with contextlib.suppress(ProcessLookupError, PermissionError, OSError):
                self.process.kill()
            await self.process.wait()
        shutil.rmtree(self.user_data_dir, ignore_errors=True)


@dataclass(slots=True)
class BrowserSession:
    """One live browser session."""

    #: The session's opaque identifier.
    id: str
    #: The tenant that owns the session.
    tenant_id: uuid.UUID
    #: The user that owns the session.
    user_id: uuid.UUID
    #: The conversation that owns the session.
    conversation_id: uuid.UUID
    #: The browser context the session's page lives in.
    browser_context_id: str
    #: The page target the session drives.
    target_id: str
    #: The attached DevTools session the session's commands travel over.
    cdp_session_id: str
    #: The wall-clock time the session was opened.
    created_at: datetime
    #: The wall-clock time of the session's last use.
    last_used_at: datetime
    #: The monotonic deadline after which the session is swept.
    idle_deadline: float = field(default_factory=time.monotonic)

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

    def touch(self, idle_timeout_seconds: float) -> None:
        """Record this use and extend the idle deadline.

        Args:
            idle_timeout_seconds: The idle time after which the session is
                swept.
        """
        self.last_used_at = datetime.now(UTC)
        self.idle_deadline = time.monotonic() + idle_timeout_seconds

    def idle_seconds(self) -> float:
        """Return the time since the session was last used.

        Returns:
            The idle time in seconds.
        """
        return max(0.0, (datetime.now(UTC) - self.last_used_at).total_seconds())


@dataclass(frozen=True, slots=True)
class BrowserPage:
    """What one page of a browser session looks like at one moment."""

    #: The address the browser is showing.
    url: str
    #: The title of the page.
    title: str
    #: The screenshot of the page, as PNG bytes.
    screenshot: bytes
    #: Whether the browser's history holds an earlier page.
    can_go_back: bool
    #: Whether the browser's history holds a later page.
    can_go_forward: bool
