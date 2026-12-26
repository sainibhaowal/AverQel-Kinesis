from __future__ import annotations

from .shared import (
    OPENCV_AVAILABLE,
    TESSERACT_AVAILABLE,
    UTC,
    Any,
    ComputerUseConfig,
    ComputerUseUnavailableError,
    Path,
    Settings,
    _image_dimensions,
    _render_screenshot,
    asyncio,
    base64,
    cv2,
    datetime,
    np,
    os,
    pytesseract,
    shutil,
    tempfile,
    uuid,
)  # noqa: F401  # noqa: F401


class LocalComputerRuntime:
    """Drive the host's X display through ``xdotool`` and a screenshot tool."""

    def __init__(self, config: ComputerUseConfig, settings: Settings):
        self.config = config
        self.settings = settings
        self.session_id = str(uuid.uuid4())
        self._temp_dir = (
            Path(config.temp_dir)
            if config.temp_dir
            else Path(tempfile.mkdtemp(prefix=f"deepspace_computer_{self.session_id}_"))
        )
        self._screenshot_tool = self._select_screenshot_tool()

    @staticmethod
    def _select_screenshot_tool() -> str | None:
        """Return the first available screenshot program."""
        for tool in ("scrot", "import", "gnome-screenshot", "xfce4-screenshooter", "xwd"):
            if _cu_facade()._tool_path(tool):
                return tool
        return None

    def preflight(self, *, require_input: bool = False) -> None:
        """Fail now, with install instructions, when the host cannot be driven.

        Raises:
            ComputerUseUnavailableError: A required program or display is missing.
        """
        missing: list[str] = []
        if not os.environ.get("DISPLAY"):
            missing.append("an X display (DISPLAY is unset)")
        if require_input and not _cu_facade()._tool_path("xdotool"):
            missing.append("xdotool")
        if self._screenshot_tool is None:
            missing.append("scrot or ImageMagick import")
        if missing:
            raise ComputerUseUnavailableError(
                "Computer use needs "
                + ", ".join(missing)
                + ". Install the matching xdotool and screenshot packages for your Linux distribution."
            )

    async def start(self) -> None:
        """Validate the host before the first tool call."""
        self.preflight()

    async def stop(self) -> None:
        """Remove this session's temporary screenshots."""
        if self.config.temp_dir is None:
            await asyncio.to_thread(shutil.rmtree, self._temp_dir, True)

    async def screenshot(
        self,
        format: str = "png",
        quality: int = 85,
        region: dict[str, int] | None = None,
    ) -> dict[str, Any]:
        """Capture the display or one region.

        Args:
            format: ``png`` or ``jpeg``.
            quality: JPEG quality, 1-100.
            region: Optional ``{x, y, width, height}`` crop.

        Returns:
            The base64 image, its format, and its pixel dimensions.
        """
        self.preflight()
        extension = "jpeg" if format in {"jpeg", "jpg"} else "png"
        stamp = datetime.now(UTC).strftime("%Y%m%d_%H%M%S_%f")
        raw_path = (
            self._temp_dir
            / f"screenshot_{stamp}.{extension if self._screenshot_tool != 'xwd' else 'xwd'}"
        )
        tool = self._screenshot_tool
        crop = ""
        if region:
            crop = (
                f"{int(region['width'])}x{int(region['height'])}"
                f"+{int(region['x'])}+{int(region['y'])}"
            )
        if tool == "scrot":
            argv = ["scrot", "-o", str(raw_path)]
            if crop:
                argv = [
                    "scrot",
                    "-a",
                    crop.replace("x", ",").replace("+", ","),
                    "-o",
                    str(raw_path),
                ]
        elif tool == "import":
            argv = ["import", "-window", "root"]
            if crop:
                argv.extend(["-crop", crop])
            argv.append(str(raw_path))
        elif tool == "gnome-screenshot":
            argv = ["gnome-screenshot", "-f", str(raw_path)]
        elif tool == "xfce4-screenshooter":
            argv = ["xfce4-screenshooter", "-f", "-s", str(raw_path)]
        elif tool == "xwd":
            argv = ["xwd", "-root", "-silent", "-out", str(raw_path)]
        else:  # pragma: no cover - preflight rejects this state
            raise ComputerUseUnavailableError("No screenshot program is installed")

        result = await _cu_facade()._run(argv, timeout=15.0)
        if result.returncode != 0:
            raise ComputerUseUnavailableError(
                f"{tool} could not capture the display: {result.stderr.strip()}"
            )

        final_path = await _render_screenshot(
            raw_path, self._temp_dir / f"screenshot_{stamp}.{extension}", quality
        )
        width, height = await _image_dimensions(final_path)
        data = await asyncio.to_thread(final_path.read_bytes)
        if len(data) > self.config.max_screenshot_size_mb * 1024 * 1024:
            final_path.unlink(missing_ok=True)
            raise ComputerUseUnavailableError(
                f"Screenshot exceeds {self.config.max_screenshot_size_mb} MB"
            )
        encoded = base64.b64encode(data).decode()
        for path in {raw_path, final_path}:
            path.unlink(missing_ok=True)
        return {
            "image_base64": encoded,
            "width": width,
            "height": height,
            "format": extension,
        }

    async def click(
        self,
        x: int,
        y: int,
        button: str = "left",
        clicks: int = 1,
        delay_ms: int = 100,
    ) -> dict[str, Any]:
        """Move the pointer and click at one screen position."""
        self.preflight(require_input=True)
        button_number = {"left": "1", "middle": "2", "right": "3"}.get(button, "1")
        await _cu_facade()._run(["xdotool", "mousemove", "--sync", str(x), str(y)])
        for index in range(clicks):
            await _cu_facade()._run(["xdotool", "click", button_number])
            if index + 1 < clicks:
                await asyncio.sleep(delay_ms / 1000)
        return {"success": True, "x": x, "y": y, "button": button, "clicks": clicks}

    async def double_click(self, x: int, y: int) -> dict[str, Any]:
        """Double-click at one screen position."""
        return await self.click(x, y, clicks=2, delay_ms=self.config.click_delay_ms)

    async def right_click(self, x: int, y: int) -> dict[str, Any]:
        """Right-click at one screen position."""
        return await self.click(x, y, button="right")

    async def drag(
        self,
        x1: int,
        y1: int,
        x2: int,
        y2: int,
        duration_ms: int = 500,
    ) -> dict[str, Any]:
        """Press at the start, move with intermediate steps, and release."""
        self.preflight(require_input=True)
        steps = max(1, duration_ms // 50)
        await _cu_facade()._run(["xdotool", "mousemove", "--sync", str(x1), str(y1)])
        await _cu_facade()._run(["xdotool", "mousedown", "1"])
        try:
            for step in range(1, steps + 1):
                x = int(x1 + (x2 - x1) * step / steps)
                y = int(y1 + (y2 - y1) * step / steps)
                await _cu_facade()._run(["xdotool", "mousemove", "--sync", str(x), str(y)])
                await asyncio.sleep(duration_ms / 1000 / steps)
        finally:
            await _cu_facade()._run(["xdotool", "mouseup", "1"])
        return {"success": True}

    async def scroll(
        self,
        x: int,
        y: int,
        direction: str = "down",
        steps: int = 3,
        step_delay_ms: int = 100,
    ) -> dict[str, Any]:
        """Send real wheel events at one position.

        X11 maps wheel up/down to buttons 4/5 and wheel left/right to 6/7.
        """
        self.preflight(require_input=True)
        button = {"up": "4", "down": "5", "left": "6", "right": "7"}[direction]
        await _cu_facade()._run(["xdotool", "mousemove", "--sync", str(x), str(y)])
        for _ in range(steps):
            await _cu_facade()._run(["xdotool", "click", button])
            await asyncio.sleep(step_delay_ms / 1000)
        return {"success": True, "direction": direction, "steps": steps}

    async def type_text(self, text: str, delay_ms: int = 50) -> dict[str, Any]:
        """Type text into the focused window.

        ``--`` ends option parsing, so text starting with ``-`` is typed
        verbatim instead of being read as an xdotool flag.
        """
        self.preflight(require_input=True)
        await _cu_facade()._run(
            ["xdotool", "type", "--delay", str(delay_ms), "--", text],
            timeout=max(30.0, len(text) * delay_ms / 1000 + 10),
        )
        return {"success": True, "chars_typed": len(text)}

    async def key(self, key: str, modifiers: list[str] | None = None) -> dict[str, Any]:
        """Press one key, optionally with modifiers held."""
        self.preflight(require_input=True)
        chord = "+".join([*(modifiers or []), key])
        await _cu_facade()._run(["xdotool", "key", "--clearmodifiers", chord])
        return {"success": True}

    async def hotkey(self, keys: list[str]) -> dict[str, Any]:
        """Press several keys as one chord."""
        self.preflight(require_input=True)
        await _cu_facade()._run(["xdotool", "key", "--clearmodifiers", "+".join(keys)])
        return {"success": True}

    async def wait(self, seconds: float = 1.0, condition: str | None = None) -> dict[str, Any]:
        """Sleep for a bounded interval."""
        await asyncio.sleep(max(0.0, min(seconds, 300.0)))
        return {"success": True, "waited_seconds": seconds}

    async def find_image(
        self,
        template_base64: str,
        threshold: float = 0.8,
        region: dict[str, int] | None = None,
    ) -> dict[str, Any]:
        """Locate a template image on screen with normalized correlation."""
        if not OPENCV_AVAILABLE:
            raise ComputerUseUnavailableError(
                "Image search needs OpenCV. Install with: pip install opencv-python"
            )
        template_bytes = base64.b64decode(template_base64)
        template = cv2.imdecode(np.frombuffer(template_bytes, np.uint8), cv2.IMREAD_COLOR)
        if template is None:
            raise ValueError("template_base64 is not a decodable image")
        screenshot = await self.screenshot(region=region)
        screen_bytes = base64.b64decode(screenshot["image_base64"])
        screen = cv2.imdecode(np.frombuffer(screen_bytes, np.uint8), cv2.IMREAD_COLOR)
        if screen is None:  # pragma: no cover - screenshot always renders an image
            raise ComputerUseUnavailableError("The screenshot could not be decoded")
        result = cv2.matchTemplate(screen, template, cv2.TM_CCOEFF_NORMED)
        _, score, _, location = cv2.minMaxLoc(result)
        height, width = template.shape[:2]
        found = bool(score >= threshold)
        offset_x = int(region["x"]) if region else 0
        offset_y = int(region["y"]) if region else 0
        return {
            "found": found,
            "confidence": float(score),
            "location": (
                {"x": int(location[0]) + offset_x, "y": int(location[1]) + offset_y}
                if found
                else None
            ),
            "size": {"width": int(width), "height": int(height)},
        }

    async def ocr(
        self,
        region: dict[str, int] | None = None,
        language: str = "eng",
    ) -> dict[str, Any]:
        """Read text from the screen with Tesseract."""
        if not (TESSERACT_AVAILABLE and pytesseract is not None):
            raise ComputerUseUnavailableError(
                "OCR needs Tesseract. Install with: "
                "sudo apt-get install tesseract-ocr && pip install pytesseract"
            )
        screenshot = await self.screenshot(region=region)
        handle, path = tempfile.mkstemp(suffix=".png", dir=self._temp_dir)
        os.close(handle)
        try:
            Path(path).write_bytes(base64.b64decode(screenshot["image_base64"]))
            text = await asyncio.to_thread(pytesseract.image_to_string, path, lang=language)
        finally:
            Path(path).unlink(missing_ok=True)
        return {"text": text.strip()}


def _cu_facade() -> Any:
    from app.deepspace.services.tools.web_os import computer_use as _m

    return _m
