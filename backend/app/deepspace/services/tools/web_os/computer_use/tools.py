from __future__ import annotations

from typing import Literal

from .shared import (
    Any,
    Field,
    NativeToolSpec,
    ToolArguments,
    ToolContext,
    _runtime,
    array_property,
    asyncio,
    define_native_tool,
    integer_property,
    number_property,
    object_property,
    string_property,
)  # noqa: F401


class ComputerScreenshotArguments(ToolArguments):
    """Capture the desktop or one region."""

    format: Literal["png", "jpeg"] | None = None
    quality: int | None = Field(default=None, ge=1, le=100)
    region: dict[str, int] | None = None


class ComputerClickArguments(ToolArguments):
    """Click at one screen position."""

    x: int = Field(ge=0)
    y: int = Field(ge=0)
    button: Literal["left", "right", "middle"] | None = None
    clicks: int | None = Field(default=None, ge=1, le=3)
    delay_ms: int | None = Field(default=None, ge=0, le=5_000)


class ComputerDoubleClickArguments(ToolArguments):
    """Double-click at one screen position."""

    x: int = Field(ge=0)
    y: int = Field(ge=0)


class ComputerRightClickArguments(ToolArguments):
    """Right-click at one screen position."""

    x: int = Field(ge=0)
    y: int = Field(ge=0)


class ComputerDragArguments(ToolArguments):
    """Drag between two screen positions."""

    x1: int = Field(ge=0)
    y1: int = Field(ge=0)
    x2: int = Field(ge=0)
    y2: int = Field(ge=0)
    duration_ms: int | None = Field(default=None, ge=50, le=10_000)


class ComputerScrollArguments(ToolArguments):
    """Scroll with the wheel at one position."""

    x: int = Field(ge=0)
    y: int = Field(ge=0)
    direction: Literal["up", "down", "left", "right"]
    steps: int | None = Field(default=None, ge=1, le=50)
    step_delay_ms: int | None = Field(default=None, ge=10, le=1_000)


class ComputerTypeArguments(ToolArguments):
    """Type text into the focused window."""

    text: str = Field(min_length=1, max_length=10_000)
    delay_ms: int | None = Field(default=None, ge=0, le=1_000)


class ComputerKeyArguments(ToolArguments):
    """Press one key with optional modifiers."""

    key: str = Field(min_length=1, max_length=50)
    modifiers: list[str] | None = Field(default=None, max_length=4)


class ComputerHotkeyArguments(ToolArguments):
    """Press several keys as one chord."""

    keys: list[str] = Field(min_length=2, max_length=5)


class ComputerWaitArguments(ToolArguments):
    """Wait before the next desktop action."""

    seconds: float | None = Field(default=None, ge=0, le=300)
    condition: str | None = Field(default=None, max_length=500)


class ComputerFindImageArguments(ToolArguments):
    """Find a template image on screen."""

    template_base64: str = Field(min_length=1)
    threshold: float | None = Field(default=None, ge=0, le=1)
    region: dict[str, int] | None = None


class ComputerOcrArguments(ToolArguments):
    """Read text from the screen."""

    region: dict[str, int] | None = None
    language: str | None = Field(default=None, max_length=40)


async def _computer_screenshot(arguments: dict[str, Any], context: ToolContext) -> dict[str, Any]:
    runtime = await _runtime(context)
    return await runtime.screenshot(
        arguments.get("format", "png"), arguments.get("quality", 85), arguments.get("region")
    )


async def _computer_click(arguments: dict[str, Any], context: ToolContext) -> dict[str, Any]:
    runtime = await _runtime(context)
    return await runtime.click(
        arguments["x"],
        arguments["y"],
        arguments.get("button", "left"),
        arguments.get("clicks", 1),
        arguments.get("delay_ms", 100),
    )


async def _computer_double_click(arguments: dict[str, Any], context: ToolContext) -> dict[str, Any]:
    runtime = await _runtime(context)
    return await runtime.double_click(arguments["x"], arguments["y"])


async def _computer_right_click(arguments: dict[str, Any], context: ToolContext) -> dict[str, Any]:
    runtime = await _runtime(context)
    return await runtime.right_click(arguments["x"], arguments["y"])


async def _computer_drag(arguments: dict[str, Any], context: ToolContext) -> dict[str, Any]:
    runtime = await _runtime(context)
    return await runtime.drag(
        arguments["x1"],
        arguments["y1"],
        arguments["x2"],
        arguments["y2"],
        arguments.get("duration_ms", 500),
    )


async def _computer_scroll(arguments: dict[str, Any], context: ToolContext) -> dict[str, Any]:
    runtime = await _runtime(context)
    return await runtime.scroll(
        arguments["x"],
        arguments["y"],
        arguments.get("direction", "down"),
        arguments.get("steps", 3),
        arguments.get("step_delay_ms", 100),
    )


async def _computer_type(arguments: dict[str, Any], context: ToolContext) -> dict[str, Any]:
    runtime = await _runtime(context)
    return await runtime.type_text(arguments["text"], arguments.get("delay_ms", 50))


async def _computer_key(arguments: dict[str, Any], context: ToolContext) -> dict[str, Any]:
    runtime = await _runtime(context)
    return await runtime.key(arguments["key"], arguments.get("modifiers"))


async def _computer_hotkey(arguments: dict[str, Any], context: ToolContext) -> dict[str, Any]:
    runtime = await _runtime(context)
    return await runtime.hotkey(arguments["keys"])


async def _computer_wait(arguments: dict[str, Any], context: ToolContext) -> dict[str, Any]:
    del context
    seconds = max(0.0, min(float(arguments.get("seconds", 1.0)), 300.0))
    await asyncio.sleep(seconds)
    return {"success": True, "waited_seconds": seconds}


async def _computer_find_image(arguments: dict[str, Any], context: ToolContext) -> dict[str, Any]:
    runtime = await _runtime(context)
    return await runtime.find_image(
        arguments["template_base64"],
        arguments.get("threshold", 0.8),
        arguments.get("region"),
    )


async def _computer_ocr(arguments: dict[str, Any], context: ToolContext) -> dict[str, Any]:
    runtime = await _runtime(context)
    return await runtime.ocr(arguments.get("region"), arguments.get("language", "eng"))


COMPUTER_USE_TOOLS: list[NativeToolSpec] = [
    define_native_tool(
        name="computer_screenshot",
        description="Capture the desktop or one region of it",
        properties={
            "format": string_property("Image format", enum=["png", "jpeg"]),
            "quality": integer_property("JPEG quality", minimum=1, maximum=100),
            "region": object_property("Crop region {x, y, width, height}"),
        },
        required=[],
        arguments_model=ComputerScreenshotArguments,
        mode="read",
        handler=_computer_screenshot,
    ),
    define_native_tool(
        name="computer_click",
        description="Click at screen coordinates",
        properties={
            "x": integer_property("X coordinate", minimum=0),
            "y": integer_property("Y coordinate", minimum=0),
            "button": string_property("Mouse button", enum=["left", "right", "middle"]),
            "clicks": integer_property("Number of clicks", minimum=1, maximum=3),
            "delay_ms": integer_property(
                "Delay between clicks in milliseconds", minimum=0, maximum=5_000
            ),
        },
        required=["x", "y"],
        arguments_model=ComputerClickArguments,
        mode="write",
        handler=_computer_click,
    ),
    define_native_tool(
        name="computer_double_click",
        description="Double-click at screen coordinates",
        properties={
            "x": integer_property("X coordinate", minimum=0),
            "y": integer_property("Y coordinate", minimum=0),
        },
        required=["x", "y"],
        arguments_model=ComputerDoubleClickArguments,
        mode="write",
        handler=_computer_double_click,
    ),
    define_native_tool(
        name="computer_right_click",
        description="Right-click at screen coordinates",
        properties={
            "x": integer_property("X coordinate", minimum=0),
            "y": integer_property("Y coordinate", minimum=0),
        },
        required=["x", "y"],
        arguments_model=ComputerRightClickArguments,
        mode="write",
        handler=_computer_right_click,
    ),
    define_native_tool(
        name="computer_drag",
        description="Drag the pointer from one position to another",
        properties={
            "x1": integer_property("Start X", minimum=0),
            "y1": integer_property("Start Y", minimum=0),
            "x2": integer_property("End X", minimum=0),
            "y2": integer_property("End Y", minimum=0),
            "duration_ms": integer_property(
                "Drag duration in milliseconds", minimum=50, maximum=10_000
            ),
        },
        required=["x1", "y1", "x2", "y2"],
        arguments_model=ComputerDragArguments,
        mode="write",
        handler=_computer_drag,
    ),
    define_native_tool(
        name="computer_scroll",
        description="Scroll with the mouse wheel at a position",
        properties={
            "x": integer_property("X coordinate", minimum=0),
            "y": integer_property("Y coordinate", minimum=0),
            "direction": string_property("Scroll direction", enum=["up", "down", "left", "right"]),
            "steps": integer_property("Wheel steps", minimum=1, maximum=50),
            "step_delay_ms": integer_property(
                "Delay between wheel steps in milliseconds", minimum=10, maximum=1_000
            ),
        },
        required=["x", "y", "direction"],
        arguments_model=ComputerScrollArguments,
        mode="write",
        handler=_computer_scroll,
    ),
    define_native_tool(
        name="computer_type",
        description="Type text into the focused window",
        properties={
            "text": string_property("Text to type", min_length=1, max_length=10_000),
            "delay_ms": integer_property(
                "Delay between keystrokes in milliseconds", minimum=0, maximum=1_000
            ),
        },
        required=["text"],
        arguments_model=ComputerTypeArguments,
        mode="write",
        handler=_computer_type,
    ),
    define_native_tool(
        name="computer_key",
        description="Press one key, optionally with modifiers",
        properties={
            "key": string_property("Key name", min_length=1, max_length=50),
            "modifiers": array_property("Modifier keys", max_items=4),
        },
        required=["key"],
        arguments_model=ComputerKeyArguments,
        mode="write",
        handler=_computer_key,
    ),
    define_native_tool(
        name="computer_hotkey",
        description="Press several keys as one chord",
        properties={
            "keys": array_property("Keys in chord order", min_items=2, max_items=5),
        },
        required=["keys"],
        arguments_model=ComputerHotkeyArguments,
        mode="write",
        handler=_computer_hotkey,
    ),
    define_native_tool(
        name="computer_wait",
        description="Wait before the next desktop action",
        properties={
            "seconds": number_property("Seconds to wait", minimum=0, maximum=300),
            "condition": string_property(
                "Optional note describing what is awaited", max_length=500
            ),
        },
        required=[],
        arguments_model=ComputerWaitArguments,
        mode="read",
        handler=_computer_wait,
    ),
    define_native_tool(
        name="computer_find_image",
        description="Find a template image on screen",
        properties={
            "template_base64": string_property("Template image as base64", min_length=1),
            "threshold": number_property("Match threshold", minimum=0, maximum=1),
            "region": object_property("Search region {x, y, width, height}"),
        },
        required=["template_base64"],
        arguments_model=ComputerFindImageArguments,
        mode="read",
        handler=_computer_find_image,
    ),
    define_native_tool(
        name="computer_ocr",
        description="Read text from the screen with OCR",
        properties={
            "region": object_property("OCR region {x, y, width, height}"),
            "language": string_property("Tesseract language", max_length=40),
        },
        required=[],
        arguments_model=ComputerOcrArguments,
        mode="read",
        handler=_computer_ocr,
    ),
]
