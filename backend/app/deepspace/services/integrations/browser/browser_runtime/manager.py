from __future__ import annotations

from .shared import (
    BLANK_URL,
    DEFAULT_IDLE_TIMEOUT_SECONDS,
    DEFAULT_LAUNCH_TIMEOUT_SECONDS,
    DEFAULT_LOAD_TIMEOUT_SECONDS,
    DEFAULT_MAX_SESSIONS,
    DEFAULT_SWEEP_INTERVAL_SECONDS,
    INPUT_SETTLE_SECONDS,
    KEY_MODIFIERS,
    MAX_SCROLL_DELTA,
    MAX_TYPE_TEXT_LENGTH,
    PRESSABLE_KEYS,
    UTC,
    VIEWPORT_HEIGHT,
    VIEWPORT_WIDTH,
    Any,
    BrowserNavigationError,
    BrowserProtocolError,
    BrowserSessionLimitError,
    BrowserSessionNotFoundError,
    BrowserUnavailableError,
    Mapping,
    Sequence,
    _normalize_cdp_cookies,
    _sandbox_mode,
    _setting_float,
    _setting_str,
    asyncio,
    base64,
    browser_runtime_enabled,
    contextlib,
    datetime,
    find_browser_executable,
    time,
    uuid,
    validate_browser_url,
)  # noqa: F401  # noqa: F401  # noqa: F401
from .transport import (
    BrowserPage,
    BrowserProcess,
    BrowserSession,
)


class BrowserManager:
    """The registry of live browser sessions and the browser behind them.

    The manager starts one Chromium process for the deployment, gives every
    conversation a page of its own, sweeps the sessions that went idle, and
    answers every request for a session only to the tenant, the user, and the
    conversation that own it.
    """

    def __init__(
        self,
        *,
        executable: str | None = None,
        idle_timeout_seconds: float = DEFAULT_IDLE_TIMEOUT_SECONDS,
        max_sessions: int = DEFAULT_MAX_SESSIONS,
        launch_timeout_seconds: float = DEFAULT_LAUNCH_TIMEOUT_SECONDS,
        load_timeout_seconds: float = DEFAULT_LOAD_TIMEOUT_SECONDS,
        sweep_interval_seconds: float = DEFAULT_SWEEP_INTERVAL_SECONDS,
    ) -> None:
        """Create the manager.

        Args:
            executable: The browser binary to run, when the deployment named
                one.  Without it the manager looks for a browser on the host.
            idle_timeout_seconds: The idle time after which a session is
                swept.
            max_sessions: The number of live sessions the deployment may
                hold.
            launch_timeout_seconds: The time the browser may take to open its
                debugging port.
            load_timeout_seconds: The time a page may take to finish loading.
            sweep_interval_seconds: The time between two sweeps of the idle
                sessions.
        """
        self._sessions: dict[str, BrowserSession] = {}
        self._process: BrowserProcess | None = None
        self._lock = asyncio.Lock()
        self._sweeper: asyncio.Task[None] | None = None
        self.executable = executable
        self.idle_timeout_seconds = max(0.0, float(idle_timeout_seconds))
        self.max_sessions = max(1, int(max_sessions))
        self.launch_timeout_seconds = max(1.0, float(launch_timeout_seconds))
        self.load_timeout_seconds = max(1.0, float(load_timeout_seconds))
        self.sweep_interval_seconds = max(0.05, float(sweep_interval_seconds))

    # ------------------------------------------------------------------
    # Sessions
    # ------------------------------------------------------------------

    @property
    def browser_pid(self) -> int | None:
        """Return the process id of the browser, when one is running."""
        if self._process is None:
            return None
        return self._process.process.pid

    async def open(
        self,
        *,
        tenant_id: uuid.UUID,
        user_id: uuid.UUID,
        conversation_id: uuid.UUID,
        settings: Any,
    ) -> BrowserSession:
        """Open the browser session of one conversation.

        A conversation holds one session.  Opening it again returns the
        session it already holds.

        Args:
            tenant_id: The tenant that owns the session.
            user_id: The user that owns the session.
            conversation_id: The conversation that owns the session.
            settings: The deployment settings in force.

        Returns:
            The live session.

        Raises:
            BrowserUnavailableError: When the deployment has no browser
                runtime, or the host has no browser to run.
            BrowserSessionLimitError: When the deployment's session limit is
                reached.
            BrowserProtocolError: When the browser does not answer.
        """
        if not browser_runtime_enabled(settings):
            raise BrowserUnavailableError(
                "This deployment has no browser runtime. Turn it on with the "
                "deepspace_browser_enabled setting."
            )
        async with self._lock:
            await self._sweep_locked()
            existing = self.session_for_conversation(
                tenant_id=tenant_id,
                user_id=user_id,
                conversation_id=conversation_id,
            )
            idle_timeout = _setting_float(
                settings,
                "deepspace_browser_idle_timeout_seconds",
                self.idle_timeout_seconds,
            )
            if existing is not None:
                existing.touch(idle_timeout)
                return existing
            if len(self._sessions) >= self.max_sessions:
                raise BrowserSessionLimitError(
                    "This deployment already holds its maximum number of live browser sessions."
                )
            browser = await self._ensure_process(settings)
            context = await browser.connection.send(
                "Target.createBrowserContext",
                {"disposeOnDetach": False},
            )
            browser_context_id = str(context.get("browserContextId") or "")
            target = await browser.connection.send(
                "Target.createTarget",
                {"url": "about:blank", "browserContextId": browser_context_id},
            )
            target_id = str(target.get("targetId") or "")
            attached = await browser.connection.send(
                "Target.attachToTarget",
                {"targetId": target_id, "flatten": True},
            )
            cdp_session_id = str(attached.get("sessionId") or "")
            await browser.connection.send("Page.enable", session_id=cdp_session_id)
            await browser.connection.send("Runtime.enable", session_id=cdp_session_id)
            await browser.connection.send(
                "Emulation.setDeviceMetricsOverride",
                {
                    "width": VIEWPORT_WIDTH,
                    "height": VIEWPORT_HEIGHT,
                    "deviceScaleFactor": 1,
                    "mobile": False,
                },
                session_id=cdp_session_id,
            )
            now = datetime.now(UTC)
            session = BrowserSession(
                id=uuid.uuid4().hex,
                tenant_id=tenant_id,
                user_id=user_id,
                conversation_id=conversation_id,
                browser_context_id=browser_context_id,
                target_id=target_id,
                cdp_session_id=cdp_session_id,
                created_at=now,
                last_used_at=now,
                idle_deadline=time.monotonic() + idle_timeout,
            )
            self._sessions[session.id] = session
            self._start_sweeper()
            return session

    def get(
        self,
        session_id: str,
        *,
        tenant_id: uuid.UUID,
        user_id: uuid.UUID,
        conversation_id: uuid.UUID,
    ) -> BrowserSession:
        """Return one session the caller owns.

        Args:
            session_id: The session's identifier.
            tenant_id: The calling tenant.
            user_id: The calling user.
            conversation_id: The calling conversation.

        Returns:
            The live session.

        Raises:
            BrowserSessionNotFoundError: When no session with that id belongs
                to the caller.
        """
        session = self._sessions.get(str(session_id))
        if session is None or not session.owned_by(
            tenant_id=tenant_id,
            user_id=user_id,
            conversation_id=conversation_id,
        ):
            raise BrowserSessionNotFoundError("No such browser session.")
        return session

    def session_for_conversation(
        self,
        *,
        tenant_id: uuid.UUID,
        user_id: uuid.UUID,
        conversation_id: uuid.UUID,
    ) -> BrowserSession | None:
        """Return the session one conversation holds.

        Args:
            tenant_id: The calling tenant.
            user_id: The calling user.
            conversation_id: The calling conversation.

        Returns:
            The session, or None when the conversation holds none.
        """
        for session in self._sessions.values():
            if session.owned_by(
                tenant_id=tenant_id,
                user_id=user_id,
                conversation_id=conversation_id,
            ):
                return session
        return None

    async def require_session(
        self,
        *,
        tenant_id: uuid.UUID,
        user_id: uuid.UUID,
        conversation_id: uuid.UUID,
        session_id: str | None = None,
    ) -> BrowserSession:
        """Return the session a request addresses.

        A request that names a session is answered only when that session
        belongs to the caller.  A request that names none is answered with
        the session the conversation holds.

        Args:
            tenant_id: The calling tenant.
            user_id: The calling user.
            conversation_id: The calling conversation.
            session_id: The session the request names, when it names one.

        Returns:
            The live session.

        Raises:
            BrowserSessionNotFoundError: When the request names no session
                the caller owns.
        """
        if session_id:
            return self.get(
                session_id,
                tenant_id=tenant_id,
                user_id=user_id,
                conversation_id=conversation_id,
            )
        session = self.session_for_conversation(
            tenant_id=tenant_id,
            user_id=user_id,
            conversation_id=conversation_id,
        )
        if session is None:
            raise BrowserSessionNotFoundError("No such browser session.")
        return session

    async def export_conversation_storage_state(
        self,
        *,
        tenant_id: uuid.UUID,
        user_id: uuid.UUID,
        conversation_id: uuid.UUID,
    ) -> dict[str, Any] | None:
        """Export cookies and active-origin localStorage for one conversation's sidebar session.

        Returns a Playwright-compatible ``storage_state`` dictionary
        (``{"cookies": [...], "origins": [...]}``), or ``None`` when no live
        sidebar browser session exists for this tenant, user, and conversation.
        """
        session = self.session_for_conversation(
            tenant_id=tenant_id,
            user_id=user_id,
            conversation_id=conversation_id,
        )
        if session is None:
            return None

        raw_cookies_result = await self._send(session, "Network.getAllCookies")
        cookies = _normalize_cdp_cookies(raw_cookies_result.get("cookies") or [])

        origins: list[dict[str, Any]] = []
        active_url: str | None = None
        with contextlib.suppress(Exception):
            eval_result = await self._send(
                session,
                "Runtime.evaluate",
                {
                    "expression": (
                        "(() => {"
                        "  const o = window.location && window.location.origin;"
                        "  const href = window.location && window.location.href;"
                        "  if (!o || (!o.startsWith('http://') && !o.startsWith('https://'))) return null;"
                        "  const items = [];"
                        "  for (let i = 0; i < window.localStorage.length; i++) {"
                        "    const k = window.localStorage.key(i);"
                        "    if (k !== null) items.push({ name: k, value: String(window.localStorage.getItem(k) ?? '') });"
                        "  }"
                        "  return { origin: o, href: href || o, localStorage: items };"
                        "})()"
                    ),
                    "returnByValue": True,
                },
            )
            value = (eval_result.get("result") or {}).get("value")
            if isinstance(value, dict) and isinstance(value.get("origin"), str):
                href = value.get("href")
                if isinstance(href, str) and href.startswith(("http://", "https://")):
                    active_url = href
                items = value.get("localStorage")
                if isinstance(items, list) and items:
                    origins.append(
                        {
                            "origin": value["origin"],
                            "localStorage": [
                                {"name": str(item["name"]), "value": str(item["value"])}
                                for item in items
                                if isinstance(item, dict) and "name" in item and "value" in item
                            ],
                        }
                    )

        state = {"cookies": cookies, "origins": origins, "active_url": active_url}
        with contextlib.suppress(Exception):
            from app.deepspace.services.integrations.browser.browser_storage_bridge import (
                save_conversation_storage_state,
            )

            save_conversation_storage_state(
                tenant_id=tenant_id,
                user_id=user_id,
                conversation_id=conversation_id,
                storage_state=state,
            )
        return state

    async def close(
        self,
        session_id: str,
        *,
        tenant_id: uuid.UUID,
        user_id: uuid.UUID,
        conversation_id: uuid.UUID,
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
        ):
            return False
        await self._close_session(session)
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
        sessions = [
            session
            for session in self._sessions.values()
            if session.owned_by(
                tenant_id=tenant_id,
                user_id=user_id,
                conversation_id=conversation_id,
            )
        ]
        for session in sessions:
            await self._close_session(session)
        return len(sessions)

    async def sweep(self) -> Sequence[str]:
        """Close the sessions that exceeded their idle lifetime.

        Returns:
            The identifiers of the sessions that were closed.
        """
        async with self._lock:
            return await self._sweep_locked()

    async def shutdown(self) -> None:
        """Close every session and stop the browser process."""
        async with self._lock:
            for session in list(self._sessions.values()):
                await self._close_session(session)
            self._stop_sweeper()
            if self._process is not None:
                await self._process.close()
                self._process = None

    # ------------------------------------------------------------------
    # Pages
    # ------------------------------------------------------------------

    async def current(
        self,
        session_id: str,
        *,
        tenant_id: uuid.UUID,
        user_id: uuid.UUID,
        conversation_id: uuid.UUID,
    ) -> BrowserPage:
        """Return what the session's page looks like now.

        Args:
            session_id: The session's identifier.
            tenant_id: The calling tenant.
            user_id: The calling user.
            conversation_id: The calling conversation.

        Returns:
            The page's address, title, and screenshot.

        Raises:
            BrowserSessionNotFoundError: When no session with that id belongs
                to the caller.
        """
        session = self.get(
            session_id,
            tenant_id=tenant_id,
            user_id=user_id,
            conversation_id=conversation_id,
        )
        return await self._capture(session)

    async def navigate(
        self,
        session_id: str,
        *,
        tenant_id: uuid.UUID,
        user_id: uuid.UUID,
        conversation_id: uuid.UUID,
        url: str,
    ) -> BrowserPage:
        """Open an address in the session's page.

        Args:
            session_id: The session's identifier.
            tenant_id: The calling tenant.
            user_id: The calling user.
            conversation_id: The calling conversation.
            url: The address to open.

        Returns:
            The page's address, title, and screenshot.

        Raises:
            BrowserSessionNotFoundError: When no session with that id belongs
                to the caller.
            BrowserNavigationError: When the address may not be opened.
        """
        session = self.get(
            session_id,
            tenant_id=tenant_id,
            user_id=user_id,
            conversation_id=conversation_id,
        )
        target = validate_browser_url(url)
        await self._send(session, "Page.navigate", {"url": target})
        await self._wait_until_ready(session)
        return await self._capture(session)

    async def back(
        self,
        session_id: str,
        *,
        tenant_id: uuid.UUID,
        user_id: uuid.UUID,
        conversation_id: uuid.UUID,
    ) -> BrowserPage:
        """Move to the earlier page in the browser's own history.

        Args:
            session_id: The session's identifier.
            tenant_id: The calling tenant.
            user_id: The calling user.
            conversation_id: The calling conversation.

        Returns:
            The page's address, title, and screenshot.

        Raises:
            BrowserSessionNotFoundError: When no session with that id belongs
                to the caller.
            BrowserNavigationError: When the browser's history holds no
                earlier page.
        """
        session = self.get(
            session_id,
            tenant_id=tenant_id,
            user_id=user_id,
            conversation_id=conversation_id,
        )
        history = await self._history(session)
        entries = history["entries"]
        current = history["currentIndex"]
        earlier = self._earlier_entry(entries, current)
        if earlier is None:
            raise BrowserNavigationError("There is no earlier page in this browser's history.")
        await self._send(session, "Page.navigateToHistoryEntry", {"entryId": earlier["id"]})
        await self._wait_until_ready(session)
        return await self._capture(session)

    async def forward(
        self,
        session_id: str,
        *,
        tenant_id: uuid.UUID,
        user_id: uuid.UUID,
        conversation_id: uuid.UUID,
    ) -> BrowserPage:
        """Move to the later page in the browser's own history.

        Args:
            session_id: The session's identifier.
            tenant_id: The calling tenant.
            user_id: The calling user.
            conversation_id: The calling conversation.

        Returns:
            The page's address, title, and screenshot.

        Raises:
            BrowserSessionNotFoundError: When no session with that id belongs
                to the caller.
            BrowserNavigationError: When the browser's history holds no later
                page.
        """
        session = self.get(
            session_id,
            tenant_id=tenant_id,
            user_id=user_id,
            conversation_id=conversation_id,
        )
        history = await self._history(session)
        entries = history["entries"]
        current = history["currentIndex"]
        later = self._later_entry(entries, current)
        if later is None:
            raise BrowserNavigationError("There is no later page in this browser's history.")
        await self._send(session, "Page.navigateToHistoryEntry", {"entryId": later["id"]})
        await self._wait_until_ready(session)
        return await self._capture(session)

    async def reload(
        self,
        session_id: str,
        *,
        tenant_id: uuid.UUID,
        user_id: uuid.UUID,
        conversation_id: uuid.UUID,
    ) -> BrowserPage:
        """Load the session's page again.

        Args:
            session_id: The session's identifier.
            tenant_id: The calling tenant.
            user_id: The calling user.
            conversation_id: The calling conversation.

        Returns:
            The page's address, title, and screenshot.

        Raises:
            BrowserSessionNotFoundError: When no session with that id belongs
                to the caller.
        """
        session = self.get(
            session_id,
            tenant_id=tenant_id,
            user_id=user_id,
            conversation_id=conversation_id,
        )
        await self._send(session, "Page.reload", {})
        await self._wait_until_ready(session)
        return await self._capture(session)

    async def click(
        self,
        session_id: str,
        *,
        x: float,
        y: float,
        tenant_id: uuid.UUID,
        user_id: uuid.UUID,
        conversation_id: uuid.UUID,
    ) -> BrowserPage:
        """Click one point of the session's page.

        Args:
            session_id: The session's identifier.
            x: The horizontal position in the page's viewport, in pixels.
            y: The vertical position in the page's viewport, in pixels.
            tenant_id: The calling tenant.
            user_id: The calling user.
            conversation_id: The calling conversation.

        Returns:
            The page's address, title, and screenshot.

        Raises:
            BrowserSessionNotFoundError: When no session with that id belongs
                to the caller.
            BrowserNavigationError: When the point is outside the viewport.
        """
        session = self.get(
            session_id,
            tenant_id=tenant_id,
            user_id=user_id,
            conversation_id=conversation_id,
        )
        point_x = float(x)
        point_y = float(y)
        if not (0 <= point_x < VIEWPORT_WIDTH and 0 <= point_y < VIEWPORT_HEIGHT):
            raise BrowserNavigationError(
                f"The click position is outside the {VIEWPORT_WIDTH} by {VIEWPORT_HEIGHT} page."
            )
        await self._send(
            session,
            "Input.dispatchMouseEvent",
            {"type": "mouseMoved", "x": point_x, "y": point_y},
        )
        await self._send(
            session,
            "Input.dispatchMouseEvent",
            {
                "type": "mousePressed",
                "x": point_x,
                "y": point_y,
                "button": "left",
                "clickCount": 1,
            },
        )
        await self._send(
            session,
            "Input.dispatchMouseEvent",
            {
                "type": "mouseReleased",
                "x": point_x,
                "y": point_y,
                "button": "left",
                "clickCount": 1,
            },
        )
        await asyncio.sleep(INPUT_SETTLE_SECONDS)
        return await self._capture(session)

    async def type_text(
        self,
        session_id: str,
        *,
        text: str,
        tenant_id: uuid.UUID,
        user_id: uuid.UUID,
        conversation_id: uuid.UUID,
    ) -> BrowserPage:
        """Insert text into the focused field of the session's page.

        Args:
            session_id: The session's identifier.
            text: The text to insert.
            tenant_id: The calling tenant.
            user_id: The calling user.
            conversation_id: The calling conversation.

        Returns:
            The page's address, title, and screenshot.

        Raises:
            BrowserSessionNotFoundError: When no session with that id belongs
                to the caller.
            BrowserNavigationError: When the text is empty or too long.
        """
        session = self.get(
            session_id,
            tenant_id=tenant_id,
            user_id=user_id,
            conversation_id=conversation_id,
        )
        if not text:
            raise BrowserNavigationError("Enter text to type into the page.")
        if len(text) > MAX_TYPE_TEXT_LENGTH:
            raise BrowserNavigationError(f"Type at most {MAX_TYPE_TEXT_LENGTH} characters at once.")
        await self._send(session, "Input.insertText", {"text": text})
        await asyncio.sleep(INPUT_SETTLE_SECONDS)
        return await self._capture(session)

    async def press_key(
        self,
        session_id: str,
        *,
        key: str,
        modifiers: Sequence[str] = (),
        tenant_id: uuid.UUID,
        user_id: uuid.UUID,
        conversation_id: uuid.UUID,
    ) -> BrowserPage:
        """Press one key in the session's page.

        Args:
            session_id: The session's identifier.
            key: The key to press.
            modifiers: The modifier keys held while the key is pressed.
            tenant_id: The calling tenant.
            user_id: The calling user.
            conversation_id: The calling conversation.

        Returns:
            The page's address, title, and screenshot.

        Raises:
            BrowserSessionNotFoundError: When no session with that id belongs
                to the caller.
            BrowserNavigationError: When the key or a modifier is not
                supported.
        """
        session = self.get(
            session_id,
            tenant_id=tenant_id,
            user_id=user_id,
            conversation_id=conversation_id,
        )
        definition = PRESSABLE_KEYS.get(key)
        if definition is None:
            raise BrowserNavigationError(f"The {key!r} key is not supported.")
        modifier_bits = 0
        for modifier in modifiers:
            bit = KEY_MODIFIERS.get(modifier)
            if bit is None:
                raise BrowserNavigationError(f"The {modifier!r} modifier is not supported.")
            modifier_bits |= bit
        key_value, code, virtual_key_code = definition
        key_down: dict[str, Any] = {
            "type": "keyDown",
            "key": key_value,
            "code": code,
            "windowsVirtualKeyCode": virtual_key_code,
            "modifiers": modifier_bits,
        }
        if key == "Enter":
            key_down["text"] = "\r"
        elif key == "Space":
            key_down["text"] = " "
        await self._send(session, "Input.dispatchKeyEvent", key_down)
        await self._send(
            session,
            "Input.dispatchKeyEvent",
            {
                "type": "keyUp",
                "key": key_value,
                "code": code,
                "windowsVirtualKeyCode": virtual_key_code,
                "modifiers": modifier_bits,
            },
        )
        await asyncio.sleep(INPUT_SETTLE_SECONDS)
        return await self._capture(session)

    async def scroll(
        self,
        session_id: str,
        *,
        delta_x: float,
        delta_y: float,
        tenant_id: uuid.UUID,
        user_id: uuid.UUID,
        conversation_id: uuid.UUID,
    ) -> BrowserPage:
        """Scroll the session's page from its centre.

        Args:
            session_id: The session's identifier.
            delta_x: The horizontal distance to scroll, in pixels.
            delta_y: The vertical distance to scroll, in pixels.
            tenant_id: The calling tenant.
            user_id: The calling user.
            conversation_id: The calling conversation.

        Returns:
            The page's address, title, and screenshot.

        Raises:
            BrowserSessionNotFoundError: When no session with that id belongs
                to the caller.
        """
        session = self.get(
            session_id,
            tenant_id=tenant_id,
            user_id=user_id,
            conversation_id=conversation_id,
        )
        scroll_x = max(-MAX_SCROLL_DELTA, min(MAX_SCROLL_DELTA, float(delta_x)))
        scroll_y = max(-MAX_SCROLL_DELTA, min(MAX_SCROLL_DELTA, float(delta_y)))
        await self._send(
            session,
            "Input.dispatchMouseEvent",
            {
                "type": "mouseWheel",
                "x": VIEWPORT_WIDTH // 2,
                "y": VIEWPORT_HEIGHT // 2,
                "deltaX": scroll_x,
                "deltaY": scroll_y,
            },
        )
        await asyncio.sleep(INPUT_SETTLE_SECONDS)
        return await self._capture(session)

    # ------------------------------------------------------------------
    # Internals
    # ------------------------------------------------------------------

    async def _ensure_process(self, settings: Any) -> BrowserProcess:
        """Return the browser process, starting one when it is needed.

        Args:
            settings: The deployment settings in force.

        Returns:
            The running browser.

        Raises:
            BrowserUnavailableError: When the host has no browser to run.
        """
        if self._process is not None:
            if self._process.process.returncode is None:
                return self._process
            # The browser is gone, and the pages it held went with it.
            for session in list(self._sessions.values()):
                self._sessions.pop(session.id, None)
            await self._process.close()
            self._process = None
        configured = _setting_str(settings, "deepspace_browser_executable", "")
        if configured:
            executable = find_browser_executable(configured)
            if executable is None:
                raise BrowserUnavailableError(
                    f"The browser at {configured} cannot be run on this host."
                )
        else:
            executable = self.executable or find_browser_executable()
            if executable is None:
                raise BrowserUnavailableError(
                    "No Chromium browser was found on this host. Name one with the "
                    "deepspace_browser_executable setting."
                )
        self.executable = executable
        self._process = await BrowserProcess.start(
            executable=executable,
            launch_timeout_seconds=self.launch_timeout_seconds,
            mode=_sandbox_mode(settings),
        )
        return self._process

    async def _send(
        self,
        session: BrowserSession,
        method: str,
        params: Mapping[str, Any] | None = None,
    ) -> dict[str, Any]:
        """Send one command to the session's page.

        Args:
            session: The session the command belongs to.
            method: The DevTools method to call.
            params: The command's parameters.

        Returns:
            The answer's result.

        Raises:
            BrowserProtocolError: When the browser does not answer.
        """
        if self._process is None:
            raise BrowserProtocolError("The browser is not running.")
        return await self._process.connection.send(
            method,
            params,
            session_id=session.cdp_session_id,
            timeout_seconds=self.load_timeout_seconds,
        )

    async def _history(self, session: BrowserSession) -> dict[str, Any]:
        """Read the browser's own history for the session's page.

        Args:
            session: The session the history belongs to.

        Returns:
            The history's entries and the index of the current entry.
        """
        result = await self._send(session, "Page.getNavigationHistory")
        entries = result.get("entries")
        if not isinstance(entries, list) or not entries:
            return {"entries": [], "currentIndex": 0}
        current = result.get("currentIndex")
        index = int(current) if isinstance(current, int) else 0
        index = max(0, min(index, len(entries) - 1))
        return {"entries": entries, "currentIndex": index}

    async def _wait_until_ready(self, session: BrowserSession) -> None:
        """Wait until the session's page has finished loading.

        A page that never finishes loading does not hold the caller past the
        load timeout.

        Args:
            session: The session whose page is loading.
        """
        deadline = time.monotonic() + self.load_timeout_seconds
        while time.monotonic() < deadline:
            try:
                result = await self._send(
                    session,
                    "Runtime.evaluate",
                    {"expression": "document.readyState", "returnByValue": True},
                )
            except BrowserProtocolError:
                # The page is replacing its execution context; try again.
                await asyncio.sleep(0.1)
                continue
            value = result.get("result")
            if isinstance(value, dict) and value.get("value") == "complete":
                return
            await asyncio.sleep(0.1)

    async def _capture(self, session: BrowserSession) -> BrowserPage:
        """Read what the session's page looks like now.

        Args:
            session: The session whose page is read.

        Returns:
            The page's address, title, and screenshot.
        """
        history = await self._history(session)
        entries = history["entries"]
        current = history["currentIndex"]
        url = str(entries[current].get("url") or "") if entries else ""
        title = await self._title(session)
        screenshot = await self._screenshot(session)
        if url.startswith(("http://", "https://")):
            with contextlib.suppress(Exception):
                await self.export_conversation_storage_state(
                    tenant_id=session.tenant_id,
                    user_id=session.user_id,
                    conversation_id=session.conversation_id,
                )
        return BrowserPage(
            url=url,
            title=title,
            screenshot=screenshot,
            can_go_back=self._earlier_entry(entries, current) is not None,
            can_go_forward=self._later_entry(entries, current) is not None,
        )

    @staticmethod
    def _earlier_entry(entries: list[dict[str, Any]], current: int) -> dict[str, Any] | None:
        """Return the entry before the current one that is a real page.

        The page a session starts on is a blank page, and it is not a page the
        user can go back to.

        Args:
            entries: The browser's history entries.
            current: The index of the current entry.

        Returns:
            The entry, or None when the history holds no earlier page.
        """
        for index in range(current - 1, -1, -1):
            if str(entries[index].get("url") or "") != BLANK_URL:
                return entries[index]
        return None

    @staticmethod
    def _later_entry(entries: list[dict[str, Any]], current: int) -> dict[str, Any] | None:
        """Return the entry after the current one.

        Args:
            entries: The browser's history entries.
            current: The index of the current entry.

        Returns:
            The entry, or None when the history holds no later page.
        """
        for index in range(current + 1, len(entries)):
            return entries[index]
        return None

    async def _title(self, session: BrowserSession) -> str:
        """Read the title of the session's page.

        Args:
            session: The session whose page is read.

        Returns:
            The page's title, or an empty string when it cannot be read.
        """
        try:
            result = await self._send(
                session,
                "Runtime.evaluate",
                {"expression": "document.title", "returnByValue": True},
            )
        except BrowserProtocolError:
            return ""
        value = result.get("result")
        if isinstance(value, dict) and isinstance(value.get("value"), str):
            return str(value["value"])
        return ""

    async def _screenshot(self, session: BrowserSession) -> bytes:
        """Take a screenshot of the session's page.

        Args:
            session: The session whose page is captured.

        Returns:
            The PNG bytes of the screenshot.

        Raises:
            BrowserProtocolError: When the browser returned no image.
        """
        result = await self._send(session, "Page.captureScreenshot", {"format": "png"})
        data = result.get("data")
        if not isinstance(data, str) or not data:
            raise BrowserProtocolError("The browser returned no screenshot.")
        try:
            return base64.b64decode(data)
        except (ValueError, TypeError) as exc:
            raise BrowserProtocolError("The browser returned an unreadable screenshot.") from exc

    async def _close_session(self, session: BrowserSession) -> None:
        """Close one session's page and forget the session.

        Args:
            session: The session to close.
        """
        self._sessions.pop(session.id, None)
        browser = self._process
        if browser is None:
            return
        with contextlib.suppress(BrowserProtocolError):
            await browser.connection.send("Target.closeTarget", {"targetId": session.target_id})
        with contextlib.suppress(BrowserProtocolError):
            await browser.connection.send(
                "Target.disposeBrowserContext",
                {"browserContextId": session.browser_context_id},
            )

    async def _sweep_locked(self) -> Sequence[str]:
        """Close the sessions that exceeded their idle lifetime.

        Returns:
            The identifiers of the sessions that were closed.
        """
        now = time.monotonic()
        expired = [session for session in self._sessions.values() if session.idle_deadline <= now]
        for session in expired:
            await self._close_session(session)
        return [session.id for session in expired]

    def _start_sweeper(self) -> None:
        """Start the task that closes the sessions that went idle."""
        if self._sweeper is None or self._sweeper.done():
            self._sweeper = asyncio.create_task(self._sweep_loop())

    def _stop_sweeper(self) -> None:
        """Stop the task that closes the sessions that went idle."""
        if self._sweeper is not None:
            self._sweeper.cancel()
            self._sweeper = None

    async def _sweep_loop(self) -> None:
        """Close the sessions that went idle, until the manager stops."""
        try:
            while True:
                await asyncio.sleep(self.sweep_interval_seconds)
                await self.sweep()
        except asyncio.CancelledError:
            return
