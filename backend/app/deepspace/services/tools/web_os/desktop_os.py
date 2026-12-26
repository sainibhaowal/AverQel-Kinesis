"""Desktop OS tools for DeepSpace (screen capture, clipboard, app/URL launcher, window listing)."""

from __future__ import annotations

from typing import Any

from pydantic import Field

from app.deepspace.services.permissions.desktop_tool_bridge import (
    DesktopToolBridgeError,
    dispatch_desktop_tool,
)
from app.deepspace.services.permissions.tool_registry import ToolArguments
from app.deepspace.services.tools._base import (
    NativeToolSpec,
    ToolContext,
    define_native_tool,
    string_property,
)


class DesktopScreenshotArguments(ToolArguments):
    """Capture a screenshot of the active desktop monitor."""


class DesktopReadClipboardArguments(ToolArguments):
    """Read current plain text from the desktop clipboard."""


class DesktopWriteClipboardArguments(ToolArguments):
    """Write plain text to the desktop clipboard."""

    text: str = Field(min_length=0, max_length=2_000_000)


class DesktopOpenAppArguments(ToolArguments):
    """Launch a local desktop application by name."""

    app: str = Field(min_length=1, max_length=200)


class DesktopOpenUrlArguments(ToolArguments):
    """Open an http(s) URL in the default desktop browser."""

    url: str = Field(min_length=8, max_length=2_048)


class DesktopListWindowsArguments(ToolArguments):
    """List visible desktop application windows."""


def _bridge_error_payload(tool_name: str, exc: DesktopToolBridgeError) -> dict[str, Any]:
    status = "unavailable" if exc.error_code == "DESKTOP_RUNTIME_OFFLINE" else "error"
    return {
        "status": status,
        "tool": tool_name,
        "error_code": exc.error_code,
        "message": str(exc),
    }


async def _run_desktop_bridge(
    tool_name: str,
    bridge_tool: str,
    params: dict[str, Any],
    context: ToolContext,
) -> dict[str, Any]:
    try:
        data = await dispatch_desktop_tool(
            tenant_id=str(context.auth.tenant_id),
            user_id=str(context.auth.user_id),
            tool=bridge_tool,
            params=params,
            settings=context.settings,
        )
        return {"status": "ok", **data}
    except DesktopToolBridgeError as exc:
        return _bridge_error_payload(tool_name, exc)


async def _desktop_screenshot(arguments: dict[str, Any], context: ToolContext) -> dict[str, Any]:
    del arguments
    result = await _run_desktop_bridge("desktop_screenshot", "screenshot", {}, context)
    if result.get("status") != "ok":
        return result
    image_b64 = result.pop("image_b64", None)
    if isinstance(image_b64, str) and image_b64:
        result["image_base64"] = image_b64
        result["content_type"] = "image/png"
    return result


async def _desktop_read_clipboard(
    arguments: dict[str, Any], context: ToolContext
) -> dict[str, Any]:
    del arguments
    return await _run_desktop_bridge("desktop_read_clipboard", "read_clipboard", {}, context)


async def _desktop_write_clipboard(
    arguments: dict[str, Any], context: ToolContext
) -> dict[str, Any]:
    return await _run_desktop_bridge(
        "desktop_write_clipboard",
        "write_clipboard",
        {"text": arguments["text"]},
        context,
    )


async def _desktop_open_app(arguments: dict[str, Any], context: ToolContext) -> dict[str, Any]:
    return await _run_desktop_bridge(
        "desktop_open_app",
        "open_app",
        {"app": arguments["app"]},
        context,
    )


async def _desktop_open_url(arguments: dict[str, Any], context: ToolContext) -> dict[str, Any]:
    return await _run_desktop_bridge(
        "desktop_open_url",
        "open_url",
        {"url": arguments["url"]},
        context,
    )


async def _desktop_list_windows(arguments: dict[str, Any], context: ToolContext) -> dict[str, Any]:
    del arguments
    return await _run_desktop_bridge("desktop_list_windows", "list_windows", {}, context)


DESKTOP_OS_TOOLS: tuple[NativeToolSpec, ...] = (
    define_native_tool(
        name="desktop_screenshot",
        description=(
            "Capture a screenshot of the active desktop monitor under the cursor via AverQel "
            "Desktop, returning a vision-ready PNG image and thumbnail."
        ),
        properties={},
        required=[],
        mode="read",
        arguments_model=DesktopScreenshotArguments,
        handler=_desktop_screenshot,
        concurrency_safe=True,
        deadline_seconds=25.0,
    ),
    define_native_tool(
        name="desktop_read_clipboard",
        description="Read the current plain-text contents of the user's desktop clipboard.",
        properties={},
        required=[],
        mode="read",
        arguments_model=DesktopReadClipboardArguments,
        handler=_desktop_read_clipboard,
        concurrency_safe=True,
        deadline_seconds=10.0,
    ),
    define_native_tool(
        name="desktop_write_clipboard",
        description="Copy plain text to the user's desktop clipboard.",
        properties={
            "text": string_property(
                "Plain text to place onto the desktop clipboard.",
                min_length=0,
                max_length=2_000_000,
            ),
        },
        required=["text"],
        mode="write",
        arguments_model=DesktopWriteClipboardArguments,
        handler=_desktop_write_clipboard,
        concurrency_safe=False,
        deadline_seconds=10.0,
    ),
    define_native_tool(
        name="desktop_open_app",
        description=("Launch a local desktop application by name across macOS, Linux, or Windows."),
        properties={
            "app": string_property(
                "Application name or Linux .desktop identifier (for example, 'Visual Studio Code' or 'code').",
                min_length=1,
                max_length=200,
            ),
        },
        required=["app"],
        mode="write",
        arguments_model=DesktopOpenAppArguments,
        handler=_desktop_open_app,
        concurrency_safe=False,
        deadline_seconds=15.0,
    ),
    define_native_tool(
        name="desktop_open_url",
        description="Open an http(s) URL in the user's default desktop browser.",
        properties={
            "url": string_property(
                "HTTP or HTTPS URL to open in the default browser.",
                min_length=8,
                max_length=2_048,
            ),
        },
        required=["url"],
        mode="write",
        arguments_model=DesktopOpenUrlArguments,
        handler=_desktop_open_url,
        concurrency_safe=False,
        deadline_seconds=10.0,
    ),
    define_native_tool(
        name="desktop_list_windows",
        description="List currently visible desktop applications and their open window titles.",
        properties={},
        required=[],
        mode="read",
        arguments_model=DesktopListWindowsArguments,
        handler=_desktop_list_windows,
        concurrency_safe=True,
        deadline_seconds=15.0,
    ),
)
