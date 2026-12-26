"""Desktop computer-use tools for DeepSpace.

Two runtimes implement the same desktop operations:

* :class:`LocalComputerRuntime` drives the X display of the backend host with
  ``xdotool`` and a screenshot utility (``scrot``, ImageMagick ``import``,
  ``gnome-screenshot``, or ``xwd``).
* :class:`VNCComputerRuntime` starts its own ``Xvfb`` display plus ``x11vnc``
  and speaks RFB 3.8 directly, so the desktop does not appear on the host.

The standalone Linux desktop enables the local provider by default. A runtime
that cannot find its display or system packages fails at start with the
missing prerequisites instead of failing later inside a model tool call.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from .local_runtime import LocalComputerRuntime
    from .vnc_runtime import VNCComputerRuntime

import asyncio
import base64
import importlib
import io
import logging
import os
import shutil
import struct
import subprocess
import tempfile
import uuid
from dataclasses import dataclass, replace
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Literal

from cryptography.hazmat.decrepit.ciphers.algorithms import TripleDES
from cryptography.hazmat.primitives.ciphers import Cipher, modes
from pydantic import Field

from app.core.config import Settings
from app.deepspace.services.permissions.tool_registry import ToolArguments
from app.deepspace.services.sandbox.subprocess_stdio import (
    SubprocessCollect,
    SubprocessStdio,
    spawn_with_stdio,
)
from app.deepspace.services.tools._base import (
    NativeToolSpec,
    ToolContext,
    array_property,
    define_native_tool,
    integer_property,
    number_property,
    object_property,
    string_property,
)

logger = logging.getLogger(__name__)


class ComputerUseUnavailableError(RuntimeError):
    """The configured desktop runtime cannot start on this host."""


# ──────────────────────────────────────────────────────────────────────
# Optional Python packages
# ──────────────────────────────────────────────────────────────────────

cv2: Any = None


np: Any = None


pytesseract: Any = None


try:
    cv2 = importlib.import_module("cv2")
    np = importlib.import_module("numpy")

    OPENCV_AVAILABLE = True
except ImportError:  # pragma: no cover - exercised by the dependency probe
    cv2 = None
    np = None
    OPENCV_AVAILABLE = False


try:
    pytesseract = importlib.import_module("pytesseract")

    TESSERACT_AVAILABLE = bool(shutil.which("tesseract"))
except ImportError:  # pragma: no cover - exercised by the dependency probe
    TESSERACT_AVAILABLE = False


Image: Any = None


try:
    Image = importlib.import_module("PIL.Image")

    PIL_AVAILABLE = True
except ImportError:  # pragma: no cover - exercised by the dependency probe
    Image = None
    PIL_AVAILABLE = False


# ──────────────────────────────────────────────────────────────────────
# Configuration
# ──────────────────────────────────────────────────────────────────────


@dataclass(frozen=True, slots=True)
class ComputerUseConfig:
    """Computer-use runtime configuration."""

    enabled: bool = False
    provider: str = "local"
    vnc_host: str = "127.0.0.1"
    vnc_port: int = 5900
    vnc_password: str | None = None
    display_width: int = 1920
    display_height: int = 1080
    max_screenshot_size_mb: int = 10
    action_timeout_ms: int = 30_000
    click_delay_ms: int = 100
    type_delay_ms: int = 50
    temp_dir: str | None = None

    def with_provider(self, provider: Literal["local", "vnc"]) -> ComputerUseConfig:
        """Return a copy configured for another provider.

        Args:
            provider: The provider to use in the copy.

        Returns:
            A new configuration with ``provider`` replaced.
        """
        return replace(self, provider=provider)


# ──────────────────────────────────────────────────────────────────────
# Shared helpers
# ──────────────────────────────────────────────────────────────────────


def _tool_path(name: str) -> str | None:
    """Return the absolute path of an external command, if installed."""
    return shutil.which(name)


async def _run(argv: list[str], timeout: float = 30.0) -> subprocess.CompletedProcess[str]:
    """Run one external command without a shell.

    Args:
        argv: Program and arguments.
        timeout: Seconds before the call is abandoned.

    Returns:
        The completed process with captured text output.
    """
    inherited = {
        key: value
        for key in (
            "PATH",
            "HOME",
            "LANG",
            "LC_ALL",
            "DISPLAY",
            "XAUTHORITY",
            "WAYLAND_DISPLAY",
            "XDG_RUNTIME_DIR",
            "XDG_SESSION_TYPE",
            "XDG_CURRENT_DESKTOP",
            "DBUS_SESSION_BUS_ADDRESS",
        )
        if (value := os.environ.get(key)) is not None
    }
    handle = await _cu_facade().spawn_with_stdio(
        argv,
        parent_environment=inherited,
        stdio=SubprocessStdio(
            stdin="ignore",
            stdout=SubprocessCollect(max_bytes=1_048_576),
            stderr=SubprocessCollect(max_bytes=262_144),
        ),
        grace_ms=1_000,
    )
    try:
        outcome = await asyncio.wait_for(handle.wait(), timeout=max(0.01, timeout))
    except TimeoutError:
        outcome = await handle.terminate_and_wait()
        exit_code = outcome.exit_code if outcome.exit_code is not None else -1
        stdout = handle.collect_final("stdout")
        stderr = handle.collect_final("stderr")
        return subprocess.CompletedProcess(
            argv,
            exit_code,
            stdout=(stdout or {}).get("text", ""),
            stderr=(stderr or {}).get("text", ""),
        )
    stdout = handle.collect_final("stdout")
    stderr = handle.collect_final("stderr")
    return subprocess.CompletedProcess(
        argv,
        outcome.exit_code if outcome.exit_code is not None else 0,
        stdout=(stdout or {}).get("text", ""),
        stderr=(stderr or {}).get("text", ""),
    )


async def _image_dimensions(path: Path) -> tuple[int, int]:
    """Read the pixel dimensions of a rendered screenshot."""
    if _cu_facade().PIL_AVAILABLE:
        with Image.open(path) as image:
            width, height = image.size
            return int(width), int(height)
    identify = _cu_facade()._tool_path("identify")
    if identify:
        result = await _cu_facade()._run([identify, "-format", "%w %h", str(path)], timeout=10)
        if result.returncode == 0:
            width, height = result.stdout.split()
            return int(width), int(height)
    return 0, 0


async def _render_screenshot(source: Path, target: Path, quality: int) -> Path:
    """Convert a screenshot to the requested format, applying JPEG quality."""
    if target.suffix == ".png" and source.suffix == ".png":
        return source
    convert = _cu_facade()._tool_path("convert") or _cu_facade()._tool_path("magick")
    if not convert:
        return source
    argv = [convert, str(source)]
    if target.suffix in {".jpg", ".jpeg"}:
        argv.extend(["-quality", str(quality)])
    argv.append(str(target))
    result = await _cu_facade()._run(argv, timeout=20)
    if result.returncode != 0:
        raise ComputerUseUnavailableError(
            f"Could not convert the screenshot: {result.stderr.strip()}"
        )
    return target


# ──────────────────────────────────────────────────────────────────────
# RFB (VNC) client
# ──────────────────────────────────────────────────────────────────────

#: X11 keysym values for the control keys a model can name.
_KEYSYMS = {
    "return": 0xFF0D,
    "enter": 0xFF0D,
    "tab": 0xFF09,
    "escape": 0xFF1B,
    "esc": 0xFF1B,
    "backspace": 0xFF08,
    "delete": 0xFFFF,
    "insert": 0xFF63,
    "home": 0xFF50,
    "end": 0xFF57,
    "pageup": 0xFF55,
    "pagedown": 0xFF56,
    "left": 0xFF51,
    "up": 0xFF52,
    "right": 0xFF53,
    "down": 0xFF54,
    "space": 0x0020,
    "shift": 0xFFE1,
    "ctrl": 0xFFE3,
    "control": 0xFFE3,
    "alt": 0xFFE9,
    "super": 0xFFEB,
    "meta": 0xFFEB,
    "win": 0xFFEB,
    **{f"f{number}": 0xFFBD + number for number in range(1, 13)},
}


# ──────────────────────────────────────────────────────────────────────
# Runtime selection
# ──────────────────────────────────────────────────────────────────────

_RUNTIME: LocalComputerRuntime | VNCComputerRuntime | None = None


_RUNTIME_LOCK = asyncio.Lock()


_PROVIDER_ALIASES: dict[str, Literal["local", "vnc"]] = {
    "local": "local",
    "vnc": "vnc",
    "cua": "vnc",
    "screenshot_vnc": "vnc",
}


def _config_for(settings: Settings) -> ComputerUseConfig:
    """Build the runtime configuration from deployment settings.

    ``screenshot_rdp`` is not implemented; it stays unmapped so startup
    reports the unsupported provider instead of silently using another one.
    """
    raw_provider = str(getattr(settings, "deepspace_computer_use_provider", "local"))
    provider = _PROVIDER_ALIASES.get(raw_provider, raw_provider)
    return ComputerUseConfig(
        enabled=bool(getattr(settings, "deepspace_computer_use_enabled", False)),
        provider=provider,
        vnc_host=str(getattr(settings, "deepspace_computer_use_vnc_host", "127.0.0.1")),
        vnc_port=int(getattr(settings, "deepspace_computer_use_vnc_port", 5900)),
        vnc_password=getattr(settings, "deepspace_computer_use_vnc_password", None),
        display_width=int(getattr(settings, "deepspace_computer_use_display_width", 1920)),
        display_height=int(getattr(settings, "deepspace_computer_use_display_height", 1080)),
        max_screenshot_size_mb=int(
            getattr(settings, "deepspace_computer_use_max_screenshot_size_mb", 10)
        ),
        action_timeout_ms=int(
            getattr(settings, "deepspace_computer_use_action_timeout_ms", 30_000)
        ),
        click_delay_ms=int(getattr(settings, "deepspace_computer_use_click_delay_ms", 100)),
        type_delay_ms=int(getattr(settings, "deepspace_computer_use_type_delay_ms", 50)),
        temp_dir=getattr(settings, "deepspace_computer_use_temp_dir", None),
    )


def computer_use_unavailable_reason(settings: Any, tool_name: str | None = None) -> str | None:
    """Check the selected computer operation without starting a desktop session."""
    config = _config_for(settings)
    if not config.enabled:
        return "Computer use is disabled by the deployment setting."
    if config.provider == "local":
        if tool_name == "computer_wait":
            return None
        missing: list[str] = []
        if not os.environ.get("DISPLAY"):
            missing.append("an X display (DISPLAY is unset)")
        input_tools = {
            "computer_click",
            "computer_double_click",
            "computer_drag",
            "computer_hotkey",
            "computer_key",
            "computer_right_click",
            "computer_scroll",
            "computer_type",
        }
        if (tool_name is None or tool_name in input_tools) and not _cu_facade()._tool_path(
            "xdotool"
        ):
            missing.append("xdotool")
        if not any(
            _cu_facade()._tool_path(name)
            for name in ("scrot", "import", "gnome-screenshot", "xfce4-screenshooter", "xwd")
        ):
            missing.append("scrot or ImageMagick import")
        if missing:
            return (
                "The local desktop driver needs "
                + ", ".join(missing)
                + ". Install the matching xdotool and screenshot packages for your Linux distribution."
            )
        if tool_name == "computer_find_image" and not _cu_facade().OPENCV_AVAILABLE:
            return "Image search needs OpenCV, which is not installed in this runtime."
        if tool_name == "computer_ocr" and not _cu_facade().TESSERACT_AVAILABLE:
            return "OCR needs both the pytesseract package and the Tesseract executable."
        return None
    if config.provider == "vnc":
        missing = [name for name in ("Xvfb", "x11vnc") if not _cu_facade()._tool_path(name)]
        if missing:
            return (
                "The virtual desktop driver needs "
                + " and ".join(missing)
                + ". Install the matching Xvfb and x11vnc packages for your Linux distribution."
            )
        if tool_name == "computer_screenshot" and not _cu_facade().PIL_AVAILABLE:
            return "VNC screenshots need Pillow, which is not installed in this runtime."
        if tool_name == "computer_find_image" and not _cu_facade().OPENCV_AVAILABLE:
            return "Image search needs OpenCV, which is not installed in this runtime."
        if tool_name == "computer_ocr" and not _cu_facade().TESSERACT_AVAILABLE:
            return "OCR needs both the pytesseract package and the Tesseract executable."
        return None
    return f"Unsupported computer-use provider: {config.provider}."


async def get_computer_runtime(settings: Settings) -> LocalComputerRuntime | VNCComputerRuntime:
    """Return the process-wide desktop runtime, starting it on first use.

    Args:
        settings: Deployment settings that choose and configure the provider.

    Returns:
        The running local or VNC runtime.

    Raises:
        ComputerUseUnavailableError: Computer use is disabled or cannot start.
    """
    global _RUNTIME
    async with _RUNTIME_LOCK:
        if _RUNTIME is not None:
            return _RUNTIME
        config = _config_for(settings)
        unavailable_reason = computer_use_unavailable_reason(settings)
        if unavailable_reason:
            raise ComputerUseUnavailableError(unavailable_reason)
        from .local_runtime import LocalComputerRuntime
        from .vnc_runtime import VNCComputerRuntime

        if config.provider == "vnc":
            runtime: LocalComputerRuntime | VNCComputerRuntime = VNCComputerRuntime(
                config, settings
            )
        elif config.provider == "local":
            runtime = LocalComputerRuntime(config, settings)
        else:
            raise ComputerUseUnavailableError(
                f"Unsupported computer-use provider: {config.provider}. "
                "Use 'local', 'vnc', 'cua', or 'screenshot_vnc'."
            )
        await runtime.start()
        _RUNTIME = runtime
        return runtime


async def shutdown_computer_runtime() -> None:
    """Stop the process-wide desktop runtime, if one started."""
    global _RUNTIME
    async with _RUNTIME_LOCK:
        runtime = _RUNTIME
        _RUNTIME = None
    if runtime is not None:
        await runtime.stop()


async def _runtime(context: ToolContext) -> LocalComputerRuntime | VNCComputerRuntime:
    """Tool-handler shim that reaches the runtime for this request."""
    return await get_computer_runtime(context.settings)


def _cu_facade() -> Any:
    from app.deepspace.services.tools.web_os import computer_use as _m

    return _m


__all__ = [
    "Any",
    "Cipher",
    "ComputerUseConfig",
    "ComputerUseUnavailableError",
    "Field",
    "Image",
    "Literal",
    "NativeToolSpec",
    "OPENCV_AVAILABLE",
    "PIL_AVAILABLE",
    "Path",
    "Settings",
    "SubprocessCollect",
    "SubprocessStdio",
    "TESSERACT_AVAILABLE",
    "TYPE_CHECKING",
    "ToolArguments",
    "ToolContext",
    "TripleDES",
    "UTC",
    "_KEYSYMS",
    "_PROVIDER_ALIASES",
    "_RUNTIME",
    "_RUNTIME_LOCK",
    "_config_for",
    "_cu_facade",
    "_image_dimensions",
    "_render_screenshot",
    "_run",
    "_runtime",
    "_tool_path",
    "array_property",
    "asyncio",
    "base64",
    "computer_use_unavailable_reason",
    "cv2",
    "dataclass",
    "datetime",
    "define_native_tool",
    "get_computer_runtime",
    "importlib",
    "integer_property",
    "io",
    "logger",
    "logging",
    "modes",
    "np",
    "number_property",
    "object_property",
    "os",
    "pytesseract",
    "replace",
    "shutdown_computer_runtime",
    "shutil",
    "spawn_with_stdio",
    "string_property",
    "struct",
    "subprocess",
    "tempfile",
    "uuid",
]
