from __future__ import annotations

from .shared import (
    _KEYSYMS,
    OPENCV_AVAILABLE,
    PIL_AVAILABLE,
    TESSERACT_AVAILABLE,
    Any,
    Cipher,
    ComputerUseConfig,
    ComputerUseUnavailableError,
    Image,
    Path,
    Settings,
    SubprocessStdio,
    TripleDES,
    _tool_path,
    asyncio,
    base64,
    cv2,
    io,
    modes,
    np,
    os,
    pytesseract,
    shutil,
    spawn_with_stdio,
    struct,
    tempfile,
    uuid,
)  # noqa: F401  # noqa: F401


def _keysym(name: str) -> int:
    """Map a key name or single character to its X11 keysym."""
    lowered = name.lower()
    if lowered in _KEYSYMS:
        return _KEYSYMS[lowered]
    if len(name) == 1:
        code = ord(name)
        return code if code < 0x100 else 0x01000000 + code
    raise ValueError(f"Unknown key name: {name}")


class RFBClient:
    """Minimal RFB 3.8 client that decodes raw and copy rectangles.

    The client requests 32-bit true colour pixels and only the Raw and
    CopyRect encodings, so every update it receives can be decoded without
    implementing the optional compression codecs.
    """

    def __init__(self, host: str, port: int, password: str | None = None):
        self.host = host
        self.port = port
        self.password = password
        self.width = 0
        self.height = 0
        self._reader: asyncio.StreamReader | None = None
        self._writer: asyncio.StreamWriter | None = None

    @property
    def connected(self) -> bool:
        """Whether the TCP session and handshake are complete."""
        return self._writer is not None and not self._writer.is_closing()

    async def connect(self, timeout: float = 10.0) -> None:
        """Open the connection, authenticate, and select the pixel format."""
        self._reader, self._writer = await asyncio.wait_for(
            asyncio.open_connection(self.host, self.port), timeout=timeout
        )
        await self._handshake()
        await self._set_pixel_format()
        await self._set_encodings()

    async def _handshake(self) -> None:
        """Negotiate the version and complete the chosen security type."""
        assert self._reader is not None and self._writer is not None
        version = await self._reader.readexactly(12)
        if not version.startswith(b"RFB "):
            raise ComputerUseUnavailableError("The VNC server did not send an RFB banner")
        if version >= b"RFB 003.008":
            self._writer.write(b"RFB 003.008\n")
            await self._writer.drain()
            count = (await self._reader.readexactly(1))[0]
            if count == 0:
                reason_length = struct.unpack(">I", await self._reader.readexactly(4))[0]
                reason = await self._reader.readexactly(reason_length)
                raise ComputerUseUnavailableError(
                    f"VNC server refused the connection: {reason.decode(errors='replace')}"
                )
            offered = set(await self._reader.readexactly(count))
            if 2 in offered and self.password:
                security = 2
            elif 1 in offered:
                security = 1
            else:
                raise ComputerUseUnavailableError(
                    f"VNC server offered unsupported security types: {sorted(offered)}"
                )
            self._writer.write(bytes([security]))
            await self._writer.drain()
            if security == 2:
                await self._vnc_auth()
            elif security == 1:
                result = struct.unpack(">I", await self._reader.readexactly(4))[0]
                if result != 0:
                    raise ComputerUseUnavailableError("The VNC server rejected the session")
        else:
            self._writer.write(b"RFB 003.003\n")
            await self._writer.drain()
            security = struct.unpack(">I", await self._reader.readexactly(4))[0]
            if security == 1:
                pass
            elif security == 2:
                await self._vnc_auth()
            else:
                raise ComputerUseUnavailableError(
                    f"VNC server offered unsupported security type {security}"
                )
        self._writer.write(b"\x01")
        await self._writer.drain()
        header = await self._reader.readexactly(24)
        self.width, self.height = struct.unpack(">HH", header[:4])
        name_length = struct.unpack(">I", header[20:24])[0]
        if name_length:
            # The server name is UTF-8 text the client must consume to keep
            # the stream aligned; it is not needed for input or screenshots.
            await self._reader.readexactly(name_length)

    async def _vnc_auth(self) -> None:
        """Answer the DES challenge with the configured password."""
        assert self._reader is not None and self._writer is not None
        challenge = await self._reader.readexactly(16)
        response = _vnc_auth_response(self.password or "", challenge)
        self._writer.write(response)
        await self._writer.drain()
        result = struct.unpack(">I", await self._reader.readexactly(4))[0]
        if result != 0:
            raise ComputerUseUnavailableError("VNC authentication failed")

    async def _set_pixel_format(self) -> None:
        """Ask for 32-bit true colour in the server's native byte order."""
        assert self._writer is not None
        self._writer.write(
            struct.pack(
                ">BxxxBBBBHHHBBBxxx",
                0,
                32,
                24,
                1,
                1,
                255,
                255,
                255,
                16,
                8,
                0,
            )
        )
        await self._writer.drain()

    async def _set_encodings(self) -> None:
        """Restrict updates to Raw and CopyRect."""
        assert self._writer is not None
        self._writer.write(struct.pack(">BxH", 2, 2) + struct.pack(">ii", 0, 1))
        await self._writer.drain()

    async def request_update(self, incremental: bool = False) -> None:
        """Ask for a full or incremental framebuffer update."""
        assert self._writer is not None
        self._writer.write(
            struct.pack(">BBHHHH", 3, 1 if incremental else 0, 0, 0, self.width, self.height)
        )
        await self._writer.drain()

    async def read_update(self) -> tuple[bytes, int, int]:
        """Read one framebuffer update and return tight RGBA pixels."""
        assert self._reader is not None
        message = (await self._reader.readexactly(1))[0]
        if message != 0:
            raise ComputerUseUnavailableError(f"Unexpected RFB message type {message}")
        await self._reader.readexactly(1)
        rectangles = struct.unpack(">H", await self._reader.readexactly(2))[0]
        canvas = bytearray(self.width * self.height * 4)
        for _ in range(rectangles):
            x, y, width, height, encoding = struct.unpack(
                ">HHHHi", await self._reader.readexactly(12)
            )
            if encoding == 0:
                raw = await self._reader.readexactly(width * height * 4)
                for row in range(height):
                    source = row * width * 4
                    target = ((y + row) * self.width + x) * 4
                    canvas[target : target + width * 4] = raw[source : source + width * 4]
                # RFB true colour arrives as BGRX; convert after all
                # rectangles so CopyRect sources are already in RGBA order.
            elif encoding == 1:
                source_x, source_y = struct.unpack(">HH", await self._reader.readexactly(4))
                for row in range(height):
                    source = ((source_y + row) * self.width + source_x) * 4
                    target = ((y + row) * self.width + x) * 4
                    canvas[target : target + width * 4] = canvas[source : source + width * 4]
            else:
                raise ComputerUseUnavailableError(
                    f"VNC server used unsupported encoding {encoding}"
                )
        for offset in range(0, len(canvas), 4):
            canvas[offset], canvas[offset + 2] = canvas[offset + 2], canvas[offset]
            canvas[offset + 3] = 255
        return bytes(canvas), self.width, self.height

    async def pointer(self, x: int, y: int, button_mask: int = 0) -> None:
        """Send a pointer position and button mask."""
        assert self._writer is not None
        self._writer.write(struct.pack(">BBHH", 5, button_mask, x, y))
        await self._writer.drain()

    async def key(self, keysym: int, down: bool) -> None:
        """Send one key press or release."""
        assert self._writer is not None
        self._writer.write(struct.pack(">BBxxI", 4, 1 if down else 0, keysym))
        await self._writer.drain()

    async def close(self) -> None:
        """Close the connection."""
        if self._writer is not None:
            self._writer.close()
            await self._writer.wait_closed()
            self._writer = None
            self._reader = None


def _vnc_auth_response(password: str, challenge: bytes) -> bytes:
    """Return the legacy DES response required by the RFB 3.3 wire protocol."""
    key = password[:8].ljust(8, "\x00").encode()
    # RFB reverses each password-key byte, then applies DES-ECB to the 16-byte
    # challenge. ThreeDES with K1=K2=K3 is wire-equivalent to the mandated DES.
    key = bytes(int(f"{byte:08b}"[::-1], 2) for byte in key)
    ecb = modes.ECB()  # nosec B305 -- RFB 3.3 mandates ECB-form DES challenge-response.
    encryptor = Cipher(
        TripleDES(key * 3), ecb
    ).encryptor()  # nosec B304 -- RFB 3.3 mandates DES challenge-response.
    return bytes(encryptor.update(challenge) + encryptor.finalize())


class VNCComputerRuntime:
    """Run a private Xvfb display, expose it over x11vnc, and drive it by RFB."""

    def __init__(self, config: ComputerUseConfig, settings: Settings):
        self.config = config
        self.settings = settings
        self.session_id = str(uuid.uuid4())
        self._display = f":{max(1, config.vnc_port - 5900)}"
        self._xvfb: asyncio.subprocess.Process | None = None
        self._x11vnc: asyncio.subprocess.Process | None = None
        self._client = RFBClient(config.vnc_host, config.vnc_port, config.vnc_password)
        self._temp_dir = Path(
            config.temp_dir or tempfile.mkdtemp(prefix=f"deepspace_vnc_{self.session_id}_")
        )

    async def start(self) -> None:
        """Start Xvfb and x11vnc and connect to the new display.

        Raises:
            ComputerUseUnavailableError: A required program is missing or a
                process exits before accepting a connection.
        """
        missing = [tool for tool in ("Xvfb", "x11vnc") if not _tool_path(tool)]
        if missing:
            raise ComputerUseUnavailableError(
                "The VNC provider needs "
                + " and ".join(missing)
                + ". Install with: sudo apt-get install xvfb x11vnc"
            )
        xvfb = await spawn_with_stdio(
            [
                "Xvfb",
                self._display,
                "-screen",
                "0",
                f"{self.config.display_width}x{self.config.display_height}x24",
                "-nolisten",
                "tcp",
            ],
            stdio=SubprocessStdio(stdin="ignore", stdout="ignore", stderr="pipe"),
        )
        self._xvfb = xvfb.process
        await asyncio.sleep(0.5)
        if self._xvfb.returncode is not None:
            assert self._xvfb.stderr is not None
            error = (await self._xvfb.stderr.read()).decode(errors="replace")
            raise ComputerUseUnavailableError(f"Xvfb exited at startup: {error.strip()}")
        password = self.config.vnc_password
        authentication = ["-passwd", password] if password else ["-nopw"]
        x11vnc = await spawn_with_stdio(
            [
                "x11vnc",
                "-display",
                self._display,
                "-rfbport",
                str(self.config.vnc_port),
                "-localhost",
                "-forever",
                "-shared",
                "-noxdamage",
                *authentication,
            ],
            stdio=SubprocessStdio(stdin="ignore", stdout="ignore", stderr="pipe"),
        )
        self._x11vnc = x11vnc.process
        for _ in range(40):
            if self._x11vnc.returncode is not None:
                assert self._x11vnc.stderr is not None
                error = (await self._x11vnc.stderr.read()).decode(errors="replace")
                await self.stop()
                raise ComputerUseUnavailableError(f"x11vnc exited at startup: {error.strip()}")
            try:
                await self._client.connect(timeout=1.0)
                return
            except (OSError, TimeoutError):
                await asyncio.sleep(0.25)
        await self.stop()
        raise ComputerUseUnavailableError("x11vnc did not accept a connection")

    async def stop(self) -> None:
        """Close RFB and stop both background processes."""
        await self._client.close()
        for process in (self._x11vnc, self._xvfb):
            if process is None or process.returncode is not None:
                continue
            process.terminate()
            try:
                await asyncio.wait_for(process.wait(), timeout=5)
            except TimeoutError:
                process.kill()
                await process.wait()
        if self.config.temp_dir is None:
            await asyncio.to_thread(shutil.rmtree, self._temp_dir, True)

    async def screenshot(
        self,
        format: str = "png",
        quality: int = 85,
        region: dict[str, int] | None = None,
    ) -> dict[str, Any]:
        """Capture the RFB framebuffer."""
        if not PIL_AVAILABLE:
            raise ComputerUseUnavailableError(
                "VNC screenshots need Pillow. Install with: pip install Pillow"
            )
        await self._client.request_update(incremental=False)
        pixels, width, height = await self._client.read_update()
        image = Image.frombytes("RGBA", (width, height), pixels)
        if region:
            left = int(region["x"])
            top = int(region["y"])
            image = image.crop(
                (left, top, left + int(region["width"]), top + int(region["height"]))
            )
        buffer = io.BytesIO()
        image.save(buffer, format="JPEG" if format in {"jpeg", "jpg"} else "PNG", quality=quality)
        data = buffer.getvalue()
        return {
            "image_base64": base64.b64encode(data).decode(),
            "width": image.width,
            "height": image.height,
            "format": "jpeg" if format in {"jpeg", "jpg"} else "png",
        }

    async def click(
        self,
        x: int,
        y: int,
        button: str = "left",
        clicks: int = 1,
        delay_ms: int = 100,
    ) -> dict[str, Any]:
        """Click through RFB pointer events."""
        mask = {"left": 1, "middle": 2, "right": 4}[button]
        await self._client.pointer(x, y, 0)
        for index in range(clicks):
            await self._client.pointer(x, y, mask)
            await self._client.pointer(x, y, 0)
            if index + 1 < clicks:
                await asyncio.sleep(delay_ms / 1000)
        return {"success": True, "x": x, "y": y, "button": button, "clicks": clicks}

    async def double_click(self, x: int, y: int) -> dict[str, Any]:
        """Double-click through RFB pointer events."""
        return await self.click(x, y, clicks=2)

    async def right_click(self, x: int, y: int) -> dict[str, Any]:
        """Right-click through RFB pointer events."""
        return await self.click(x, y, button="right")

    async def drag(
        self,
        x1: int,
        y1: int,
        x2: int,
        y2: int,
        duration_ms: int = 500,
    ) -> dict[str, Any]:
        """Drag with the primary button held."""
        steps = max(1, duration_ms // 50)
        await self._client.pointer(x1, y1, 1)
        for step in range(1, steps + 1):
            await self._client.pointer(
                int(x1 + (x2 - x1) * step / steps),
                int(y1 + (y2 - y1) * step / steps),
                1,
            )
            await asyncio.sleep(duration_ms / 1000 / steps)
        await self._client.pointer(x2, y2, 0)
        return {"success": True}

    async def scroll(
        self,
        x: int,
        y: int,
        direction: str = "down",
        steps: int = 3,
        step_delay_ms: int = 100,
    ) -> dict[str, Any]:
        """Scroll with X11 wheel button masks."""
        button_mask = {"up": 8, "down": 16, "left": 32, "right": 64}[direction]
        await self._client.pointer(x, y, 0)
        for _ in range(steps):
            await self._client.pointer(x, y, button_mask)
            await self._client.pointer(x, y, 0)
            await asyncio.sleep(step_delay_ms / 1000)
        return {"success": True, "direction": direction, "steps": steps}

    async def type_text(self, text: str, delay_ms: int = 50) -> dict[str, Any]:
        """Type text one keysym at a time."""
        for character in text:
            keysym = _keysym(character)
            await self._client.key(keysym, down=True)
            await self._client.key(keysym, down=False)
            if delay_ms:
                await asyncio.sleep(delay_ms / 1000)
        return {"success": True, "chars_typed": len(text)}

    async def key(self, key: str, modifiers: list[str] | None = None) -> dict[str, Any]:
        """Press one key with optional modifiers."""
        pressed = [_keysym(modifier) for modifier in (modifiers or [])]
        target = _keysym(key)
        for keysym in pressed:
            await self._client.key(keysym, down=True)
        await self._client.key(target, down=True)
        await self._client.key(target, down=False)
        for keysym in reversed(pressed):
            await self._client.key(keysym, down=False)
        return {"success": True}

    async def hotkey(self, keys: list[str]) -> dict[str, Any]:
        """Press several keys as one chord."""
        return await self.key(keys[-1], modifiers=keys[:-1])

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
        """Locate a template image in the framebuffer."""
        if not OPENCV_AVAILABLE:
            raise ComputerUseUnavailableError(
                "Image search needs OpenCV. Install with: pip install opencv-python"
            )
        template = cv2.imdecode(
            np.frombuffer(base64.b64decode(template_base64), np.uint8), cv2.IMREAD_COLOR
        )
        if template is None:
            raise ValueError("template_base64 is not a decodable image")
        screenshot = await self.screenshot(region=region)
        screen = cv2.imdecode(
            np.frombuffer(base64.b64decode(screenshot["image_base64"]), np.uint8),
            cv2.IMREAD_COLOR,
        )
        if screen is None:
            raise ComputerUseUnavailableError("The current framebuffer could not be decoded.")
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
        """Read text from the framebuffer with Tesseract."""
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
