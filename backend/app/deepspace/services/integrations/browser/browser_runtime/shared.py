"""The DeepSpace browser runtime.

The Browser tab of the side panel shows a real page.  This module owns the
Chromium process the deployment runs and the DevTools protocol connection the
panel's commands travel over.

One Chromium process serves the whole deployment.  A browser process costs
hundreds of megabytes, and the panel's pages do not need separate processes,
so the runtime starts one browser and gives every conversation a page target
inside a browser context of its own.  A context has its own cookies and its
own storage, so one conversation's pages cannot read another's.

A session belongs to the tenant, the user, and the conversation that opened
it.  The manager answers a request for a session that belongs to somebody
else exactly as it answers a request for a session that does not exist, so a
caller cannot learn that another tenant's session exists.

The browser's own history is the history.  Going back and going forward move
through the entries the browser recorded, not through a list of addresses the
caller typed, so a redirect and a link inside the page are steps in the
history like any other step.

The Chromium process never inherits the deployment's environment.  It receives
a reduced environment built the way a terminal session's child receives one,
so a credential held by the server is not readable from inside the browser.
"""

from __future__ import annotations

import asyncio
import atexit
import base64
import contextlib
import json
import os
import re
import secrets
import shutil
import signal
import tempfile
import time
import uuid
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import TYPE_CHECKING, Any

if TYPE_CHECKING:
    from .manager import BrowserManager
    from .process import BrowserProcess

from urllib.parse import urlparse, urlunparse
from weakref import WeakKeyDictionary

from app.core.lazy_import import lazy_import
from app.deepspace.services.remote.terminals import build_session_environment
from app.deepspace.services.sandbox.subprocess_stdio import (
    SubprocessCollect,
    SubprocessStdio,
    spawn_with_stdio,
)

DEFAULT_IDLE_TIMEOUT_SECONDS = 900.0

DEFAULT_MAX_SESSIONS = 16

DEFAULT_SWEEP_INTERVAL_SECONDS = 30.0

DEFAULT_LAUNCH_TIMEOUT_SECONDS = 30.0

DEFAULT_LOAD_TIMEOUT_SECONDS = 20.0

VIEWPORT_WIDTH = 1280

VIEWPORT_HEIGHT = 900

MAX_MESSAGE_BYTES = 32 * 1024 * 1024

MAX_TYPE_TEXT_LENGTH = 4_000

MAX_SCROLL_DELTA = 4_000

INPUT_SETTLE_SECONDS = 0.15

PRESSABLE_KEYS: dict[str, tuple[str, str, int]] = {
    "Enter": ("Enter", "Enter", 13),
    "Tab": ("Tab", "Tab", 9),
    "Escape": ("Escape", "Escape", 27),
    "Backspace": ("Backspace", "Backspace", 8),
    "Delete": ("Delete", "Delete", 46),
    "ArrowUp": ("ArrowUp", "ArrowUp", 38),
    "ArrowDown": ("ArrowDown", "ArrowDown", 40),
    "ArrowLeft": ("ArrowLeft", "ArrowLeft", 37),
    "ArrowRight": ("ArrowRight", "ArrowRight", 39),
    "Home": ("Home", "Home", 36),
    "End": ("End", "End", 35),
    "PageUp": ("PageUp", "PageUp", 33),
    "PageDown": ("PageDown", "PageDown", 34),
    "Space": (" ", "Space", 32),
}

KEY_MODIFIERS: dict[str, int] = {
    "Alt": 1,
    "Control": 2,
    "Meta": 4,
    "Shift": 8,
}

BROWSER_EXECUTABLE_NAMES: tuple[str, ...] = (
    "chromium",
    "chromium-browser",
    "google-chrome-stable",
    "google-chrome",
    "microsoft-edge-stable",
    "microsoft-edge",
    "msedge",
    "brave-browser",
    "brave",
    "chrome",
)

BROWSER_EXECUTABLE_PATHS: tuple[str, ...] = (
    "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
    "/Applications/Chromium.app/Contents/MacOS/Chromium",
    "/Applications/Microsoft Edge.app/Contents/MacOS/Microsoft Edge",
    "/Applications/Brave Browser.app/Contents/MacOS/Brave Browser",
    "C:\\Program Files\\Google\\Chrome\\Application\\chrome.exe",
    "C:\\Program Files (x86)\\Google\\Chrome\\Application\\chrome.exe",
    "C:\\Program Files (x86)\\Microsoft\\Edge\\Application\\msedge.exe",
    "C:\\Program Files\\Microsoft\\Edge\\Application\\msedge.exe",
    "C:\\Program Files\\BraveSoftware\\Brave-Browser\\Application\\brave.exe",
)

DEVTOOLS_PORT_FILE = "DevToolsActivePort"

BLANK_URL = "about:blank"

BROWSER_PROFILE_PREFIX = "averqel-br-"

MAX_BROWSER_TEMP_PATH = 60


class BrowserRuntimeError(RuntimeError):
    """A browser session could not be opened, used, or closed."""


class BrowserUnavailableError(BrowserRuntimeError):
    """The deployment has no browser runtime, or the host has no browser."""


class BrowserSessionNotFoundError(BrowserRuntimeError):
    """No live browser session with that id belongs to the caller."""


class BrowserSessionLimitError(BrowserRuntimeError):
    """The deployment's browser session limit is reached."""


class BrowserNavigationError(BrowserRuntimeError):
    """The browser refused the address it was asked to open."""


class BrowserProtocolError(BrowserRuntimeError):
    """The browser did not answer a DevTools protocol command."""


def _setting_bool(settings: Any, name: str, default: bool) -> bool:
    """Read one boolean setting, falling back to a default.

    Args:
        settings: The deployment settings in force.
        name: The setting's name.
        default: The value to use when the setting is absent.

    Returns:
        The setting's value.
    """
    value = getattr(settings, name, None)
    if value is None:
        return default
    if isinstance(value, str):
        return value.strip().lower() in {"1", "true", "yes", "on"}
    return bool(value)


def _setting_float(settings: Any, name: str, default: float) -> float:
    """Read one number setting, falling back to a default.

    Args:
        settings: The deployment settings in force.
        name: The setting's name.
        default: The value to use when the setting is absent or unusable.

    Returns:
        The setting's value.
    """
    try:
        value = float(getattr(settings, name, default))
    except (TypeError, ValueError):
        return default
    return value if value > 0 else default


def _setting_str(settings: Any, name: str, default: str = "") -> str:
    """Read one text setting, falling back to a default.

    Args:
        settings: The deployment settings in force.
        name: The setting's name.
        default: The value to use when the setting is absent.

    Returns:
        The setting's value.
    """
    value = getattr(settings, name, None)
    if value is None:
        return default
    return str(value).strip()


def browser_runtime_enabled(settings: Any) -> bool:
    """Report whether the deployment turned the browser runtime on.

    Args:
        settings: The deployment settings in force.

    Returns:
        True when the deployment runs a browser runtime.
    """
    return _setting_bool(settings, "deepspace_browser_enabled", False)


def validate_browser_url(value: str) -> str:
    """Return the address the browser may open.

    Only ``http`` and ``https`` addresses are opened.  The rule keeps a
    ``javascript:`` address and a ``file:`` address out of the browser, and
    the browser itself has no business reading the deployment's own disk.

    Args:
        value: The address the caller asked for.

    Returns:
        The normalized address.

    Raises:
        BrowserNavigationError: When the address is empty, is not a URL, uses
            another scheme, or carries a user name or a password.
    """
    raw = str(value or "").strip()
    if not raw:
        raise BrowserNavigationError("Enter a URL to open.")
    if any(character.isspace() for character in raw):
        raise BrowserNavigationError("Enter a full URL, for example http://localhost:3000.")
    has_scheme = bool(
        re.match(r"^(https?|javascript|about|data|file|blob|mailto):", raw, re.I)
    ) or bool(re.match(r"^[a-zA-Z][a-zA-Z0-9+.-]*://", raw))
    if not has_scheme:
        if (
            raw.startswith("localhost")
            or raw.startswith("127.0.0.1")
            or (":" in raw and not raw.startswith("http"))
        ):
            raw = f"http://{raw}"
        else:
            raw = f"https://{raw}"
    parsed = urlparse(raw)
    scheme = parsed.scheme.lower()
    if scheme and scheme not in {"http", "https"}:
        raise BrowserNavigationError("Only http:// and https:// URLs can be opened.")
    if not parsed.netloc:
        raise BrowserNavigationError("Enter a full URL, for example http://localhost:3000.")
    if parsed.username or parsed.password:
        raise BrowserNavigationError("A URL with a user name or a password cannot be opened.")
    return urlunparse(
        (scheme, parsed.netloc, parsed.path or "/", parsed.params, parsed.query, parsed.fragment)
    )


def _playwright_browser_candidates() -> list[Path]:
    """Return the Chromium builds a Playwright cache holds.

    Returns:
        The candidate paths, newest first.
    """
    candidates: list[Path] = []
    caches: list[Path] = []
    configured_cache = os.environ.get("PLAYWRIGHT_BROWSERS_PATH", "").strip()
    if configured_cache and configured_cache != "0":
        caches.append(Path(configured_cache).expanduser())
    caches.append(Path.home() / ".cache" / "ms-playwright")
    seen: set[Path] = set()
    for cache in caches:
        if cache in seen or not cache.is_dir():
            continue
        seen.add(cache)
        for directory in sorted(cache.glob("chromium-*"), reverse=True):
            candidates.append(directory / "chrome-linux64" / "chrome")
            candidates.append(
                directory / "chrome-mac" / "Chromium.app" / "Contents" / "MacOS" / "Chromium"
            )
            candidates.append(directory / "chrome-win" / "chrome.exe")
    return candidates


def _puppeteer_browser_candidates() -> list[Path]:
    """Return the Chromium builds a Puppeteer cache holds.

    A host that ran Puppeteer or Chrome for Testing already holds a Chromium
    that speaks the DevTools protocol, so the runtime uses it without a
    deployment naming a path.

    Returns:
        The candidate paths, newest first.
    """
    cache = Path.home() / ".cache" / "puppeteer" / "chrome"
    if not cache.is_dir():
        return []
    candidates: list[Path] = []
    for directory in sorted(cache.glob("linux-*"), reverse=True):
        candidates.append(directory / "chrome-linux64" / "chrome")
        candidates.append(directory / "chrome-linux" / "chrome")
    for directory in sorted(cache.glob("win*"), reverse=True):
        candidates.append(directory / "chrome-win64" / "chrome.exe")
        candidates.append(directory / "chrome-win" / "chrome.exe")
    for directory in sorted(cache.glob("mac*"), reverse=True):
        candidates.append(
            directory
            / "chrome-mac-x64"
            / "Google Chrome for Testing.app"
            / "Contents"
            / "MacOS"
            / "Google Chrome for Testing"
        )
        candidates.append(
            directory
            / "chrome-mac-arm64"
            / "Google Chrome for Testing.app"
            / "Contents"
            / "MacOS"
            / "Google Chrome for Testing"
        )
    return candidates


def find_browser_executable(configured: str | None = None) -> str | None:
    """Return the browser this host can run.

    Args:
        configured: The path the deployment named, when it named one.

    Returns:
        The path of the browser, or None when the host has none.
    """
    if configured and configured.strip():
        candidate = Path(configured.strip()).expanduser()
        if candidate.is_file() and os.access(candidate, os.X_OK):
            return str(candidate)
        return None
    from app.deepspace.services.integrations.browser import browser_runtime as _br

    # Prefer the browser installed for this Playwright version over an
    # unrelated system Chrome, which may speak an incompatible protocol.
    for candidate in _br._playwright_browser_candidates():
        if candidate.is_file() and os.access(candidate, os.X_OK):
            return str(candidate)
    for name in _br.BROWSER_EXECUTABLE_NAMES:
        found = shutil.which(name)
        if found:
            return found
    for path in _br.BROWSER_EXECUTABLE_PATHS:
        if Path(path).is_file():
            return path
    for candidate in _puppeteer_browser_candidates():
        if candidate.is_file() and os.access(candidate, os.X_OK):
            return str(candidate)
    return None


def build_browser_environment(
    user_data_dir: Path, *, mode: str = "workspace-write"
) -> dict[str, str]:
    """Build the reduced environment the Chromium process receives.

    The browser must not inherit the server's environment, because that
    environment holds the deployment's credentials.  The browser therefore
    receives the same reduced environment a terminal session's child
    receives, with the browser's own profile directory as its home.

    The browser's scratch files live in the profile directory itself.  A
    browser whose temporary directory path is long stops before it opens its
    debugging port, so the temporary directory is kept as short as the
    profile path allows.

    Args:
        user_data_dir: The directory the browser keeps its profile in.
        mode: The deployment's containment mode, reported to the browser.

    Returns:
        The environment for the browser process.
    """
    environment = build_session_environment(  # nosec B604 -- selects shell metadata; no shell=True process launch.
        workspace=user_data_dir, shell="bash", mode=mode
    )
    environment.pop("DEEPSPACE_SHELL", None)
    environment.pop("DEEPSPACE_SHELL_KIND", None)
    environment.pop("PS1", None)
    environment["DEEPSPACE_BROWSER"] = "1"
    environment["TMPDIR"] = str(user_data_dir)
    return environment


def _browser_profile_dir() -> Path:
    """Return a private directory for one browser's profile.

    The directory is created in the shortest writable directory the host
    offers, because the browser stops before it opens its debugging port when
    the path of its temporary directory is long.

    Returns:
        The empty directory the browser keeps its profile in.

    Raises:
        BrowserUnavailableError: When the host has no writable directory
            short enough for the browser's profile.
    """
    from app.deepspace.services.integrations.browser import browser_runtime as _br

    bases: list[Path] = []
    for base in (
        Path(tempfile.gettempdir()),
        Path("/tmp"),
        Path.home() / ".cache" / "averqel" / "browser",
    ):
        if base in bases:
            continue
        bases.append(base)
        try:
            base.mkdir(parents=True, exist_ok=True, mode=0o700)
        except OSError:
            continue
        if not base.is_dir() or not os.access(base, os.W_OK):
            continue
        try:
            candidate = Path(tempfile.mkdtemp(prefix=BROWSER_PROFILE_PREFIX, dir=str(base)))
        except OSError:
            continue
        if len(str(candidate)) <= _br.MAX_BROWSER_TEMP_PATH:
            return candidate
        shutil.rmtree(candidate, ignore_errors=True)
    raise BrowserUnavailableError(
        "This host has no writable directory short enough for the browser's profile."
    )


_PLAYWRIGHT_SERVER_SCRIPT = r"""
const packagePath = process.argv[1];
let input = "";
process.stdin.setEncoding("utf8");
process.stdin.on("data", (chunk) => {
  input += chunk;
  const newline = input.indexOf("\n");
  if (newline < 0) return;
  process.stdin.pause();
  let request;
  try {
    request = JSON.parse(input.slice(0, newline));
  } catch (error) {
    process.stdout.write(JSON.stringify({ error: String(error) }) + "\n");
    process.exitCode = 1;
    return;
  }
  (async () => {
    const playwright = require(packagePath);
    const browserType = playwright[request.browser_type];
    if (!browserType || typeof browserType.launchServer !== "function") {
      throw new Error("The configured Playwright browser type cannot start a managed server.");
    }
    const server = await browserType.launchServer(request.options);
    process.stdout.write(JSON.stringify({ endpoint: server.wsEndpoint() }) + "\n");
    process.stdin.resume();
    process.stdin.once("end", async () => {
      try {
        await server.close();
        process.exitCode = 0;
      } catch (error) {
        process.stderr.write(String(error));
        process.exitCode = 1;
      }
    });
  })().catch((error) => {
    process.stdout.write(JSON.stringify({ error: String(error) }) + "\n");
    process.exitCode = 1;
  });
});
"""

_LIVE_PROCESSES: set[BrowserProcess] = set()


def _terminate_live_processes() -> None:
    """Stop every browser this process started."""
    for browser in list(_LIVE_PROCESSES):
        browser.terminate()


atexit.register(_terminate_live_processes)


async def _wait_for_devtools_port(
    process: asyncio.subprocess.Process,
    user_data_dir: Path,
    timeout_seconds: float,
) -> int:
    """Wait until the browser publishes the port its DevTools endpoint uses.

    Args:
        process: The running browser process.
        user_data_dir: The directory the browser keeps its profile in.
        timeout_seconds: The time the browser may take.

    Returns:
        The port the browser listens on.

    Raises:
        BrowserUnavailableError: When the browser ends or does not publish a
            port in time.
    """
    port_file = user_data_dir / DEVTOOLS_PORT_FILE
    deadline = time.monotonic() + timeout_seconds
    while time.monotonic() < deadline:
        if process.returncode is not None:
            raise BrowserUnavailableError("The browser ended before it opened its debugging port.")
        port = _read_devtools_port(port_file)
        if port:
            return port
        await asyncio.sleep(0.1)
    raise BrowserUnavailableError("The browser did not open its debugging port in time.")


def _read_devtools_port(port_file: Path) -> int:
    """Read the port the browser published.

    Args:
        port_file: The file the browser writes the port into.

    Returns:
        The port, or 0 when the browser has not published one yet.
    """
    try:
        record = port_file.read_text(encoding="utf-8", errors="replace").splitlines()
    except OSError:
        return 0
    if not record:
        return 0
    try:
        return int(record[0].strip())
    except ValueError:
        return 0


async def _read_browser_endpoint(port: int) -> str:
    """Read the websocket URL the browser's DevTools endpoint listens on.

    Args:
        port: The port the browser listens on.

    Returns:
        The websocket URL.

    Raises:
        BrowserUnavailableError: When the browser published no endpoint.
    """
    try:
        httpx = lazy_import("httpx")
    except ImportError as exc:  # pragma: no cover - httpx is a declared dependency.
        raise BrowserUnavailableError(
            "The browser runtime needs the 'httpx' package to reach the browser."
        ) from exc
    async with httpx.AsyncClient(trust_env=False, timeout=10.0) as client:
        response = await client.get(f"http://127.0.0.1:{port}/json/version")
        response.raise_for_status()
        payload = response.json()
    url = str(payload.get("webSocketDebuggerUrl") or "")
    if not url:
        raise BrowserUnavailableError("The browser published no debugging endpoint.")
    return url


def _sandbox_mode(settings: Any) -> str:
    """Return the containment mode the deployment runs in.

    Args:
        settings: The deployment settings in force.

    Returns:
        ``read-only``, ``workspace-write``, or ``danger-full-access``.
    """
    return str(
        getattr(settings, "deepspace_sandbox_policy", None)
        or getattr(settings, "deepspace_permission_mode", "workspace-write")
    )


_MANAGERS: WeakKeyDictionary[asyncio.AbstractEventLoop, BrowserManager] = WeakKeyDictionary()

_VALID_SAME_SITE = frozenset({"Strict", "Lax", "None"})


def _normalize_cdp_cookies(raw_cookies: Any) -> list[dict[str, Any]]:
    """Convert CDP ``Storage.getCookies`` items into Playwright cookie dicts."""
    if not isinstance(raw_cookies, list):
        return []
    normalized: list[dict[str, Any]] = []
    for raw in raw_cookies:
        if not isinstance(raw, dict):
            continue
        name = raw.get("name")
        domain = raw.get("domain")
        if not isinstance(name, str) or not name or not isinstance(domain, str) or not domain:
            continue
        cookie: dict[str, Any] = {
            "name": name,
            "value": str(raw.get("value") or ""),
            "domain": domain,
            "path": str(raw.get("path") or "/"),
            "httpOnly": bool(raw.get("httpOnly", False)),
            "secure": bool(raw.get("secure", False)),
        }
        same_site = raw.get("sameSite")
        if isinstance(same_site, str) and same_site in _VALID_SAME_SITE:
            cookie["sameSite"] = same_site
        expires = raw.get("expires")
        if isinstance(expires, int | float) and expires > 0:
            cookie["expires"] = float(expires)
        normalized.append(cookie)
    return normalized


def browser_manager() -> BrowserManager:
    """Return the browser manager of the running event loop.

    Returns:
        The manager that owns this event loop's browser sessions.
    """
    loop = asyncio.get_running_loop()
    manager = _MANAGERS.get(loop)
    if manager is None:
        from .manager import BrowserManager

        manager = BrowserManager()
        _MANAGERS[loop] = manager
    return manager


__all__ = [
    "Any",
    "BLANK_URL",
    "BROWSER_EXECUTABLE_NAMES",
    "BROWSER_EXECUTABLE_PATHS",
    "BROWSER_PROFILE_PREFIX",
    "BrowserNavigationError",
    "BrowserProtocolError",
    "BrowserRuntimeError",
    "BrowserSessionLimitError",
    "BrowserSessionNotFoundError",
    "BrowserUnavailableError",
    "DEFAULT_IDLE_TIMEOUT_SECONDS",
    "DEFAULT_LAUNCH_TIMEOUT_SECONDS",
    "DEFAULT_LOAD_TIMEOUT_SECONDS",
    "DEFAULT_MAX_SESSIONS",
    "DEFAULT_SWEEP_INTERVAL_SECONDS",
    "DEVTOOLS_PORT_FILE",
    "INPUT_SETTLE_SECONDS",
    "KEY_MODIFIERS",
    "MAX_BROWSER_TEMP_PATH",
    "MAX_MESSAGE_BYTES",
    "MAX_SCROLL_DELTA",
    "MAX_TYPE_TEXT_LENGTH",
    "Mapping",
    "PRESSABLE_KEYS",
    "Path",
    "Sequence",
    "SubprocessCollect",
    "SubprocessStdio",
    "TYPE_CHECKING",
    "UTC",
    "VIEWPORT_HEIGHT",
    "VIEWPORT_WIDTH",
    "WeakKeyDictionary",
    "_LIVE_PROCESSES",
    "_MANAGERS",
    "_PLAYWRIGHT_SERVER_SCRIPT",
    "_VALID_SAME_SITE",
    "_browser_profile_dir",
    "_normalize_cdp_cookies",
    "_playwright_browser_candidates",
    "_puppeteer_browser_candidates",
    "_read_browser_endpoint",
    "_read_devtools_port",
    "_sandbox_mode",
    "_setting_bool",
    "_setting_float",
    "_setting_str",
    "_terminate_live_processes",
    "_wait_for_devtools_port",
    "asyncio",
    "atexit",
    "base64",
    "browser_manager",
    "browser_runtime_enabled",
    "build_browser_environment",
    "build_session_environment",
    "contextlib",
    "dataclass",
    "datetime",
    "field",
    "find_browser_executable",
    "json",
    "lazy_import",
    "os",
    "re",
    "secrets",
    "shutil",
    "signal",
    "spawn_with_stdio",
    "tempfile",
    "time",
    "urlparse",
    "urlunparse",
    "uuid",
    "validate_browser_url",
]
