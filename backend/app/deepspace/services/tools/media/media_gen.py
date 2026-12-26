"""Image and video generation native tools for DeepSpace."""

from __future__ import annotations

import logging
from pathlib import Path
from typing import Any

from pydantic import Field

from app.deepspace.services.integrations.media.media_gen import (
    VIDEO_DEADLINE_SECONDS,
    MediaGenError,
    generate_image,
    generate_video,
    get_media_generation_status,
)
from app.deepspace.services.permissions.tool_registry import ToolArguments
from app.deepspace.services.tools._base import (
    NativeToolSpec,
    ToolContext,
    array_property,
    boolean_property,
    define_native_tool,
    integer_property,
    string_property,
)
from app.deepspace.services.workspace.core.workspace_root import (
    WorkspacePathError,
    workspace_root_for,
)

logger = logging.getLogger(__name__)


class GenerateImageArguments(ToolArguments):
    """Generate a new image or edit existing reference images."""

    prompt: str = Field(min_length=1, max_length=10_000)
    images: list[str] | None = Field(default=None, max_length=8)
    model: str | None = Field(default=None, max_length=200)
    provider_config_id: str | None = Field(default=None, max_length=64)
    path: str | None = Field(default=None, max_length=1_024)
    size: str = Field(default="1024x1024", max_length=32)


class GenerateVideoArguments(ToolArguments):
    """Generate a video from a prompt and optional reference media."""

    prompt: str = Field(min_length=1, max_length=10_000)
    start: str | None = Field(default=None, max_length=1_024)
    end: str | None = Field(default=None, max_length=1_024)
    references: list[str] | None = Field(default=None, max_length=8)
    duration: int | None = Field(default=None, ge=1, le=120)
    aspect: str | None = Field(default=None, max_length=16)
    resolution: str | None = Field(default=None, max_length=16)
    sound: bool | None = None
    model: str | None = Field(default=None, max_length=200)
    provider_config_id: str | None = Field(default=None, max_length=64)
    path: str | None = Field(default=None, max_length=1_024)


def _workspace_root(context: ToolContext) -> Path:
    if context.workspace_root is not None:
        return context.workspace_root
    return workspace_root_for(
        context.settings,
        context.auth.tenant_id,
        context.auth.user_id,
    )


async def _list_media_models(arguments: dict[str, Any], context: ToolContext) -> dict[str, Any]:
    del arguments
    return get_media_generation_status(
        context.settings,
        db=context.db,
        tenant_id=context.auth.tenant_id,
        user_id=context.auth.user_id,
    )


async def _generate_image(arguments: dict[str, Any], context: ToolContext) -> dict[str, Any]:
    try:
        return await generate_image(
            str(arguments["prompt"]),
            workspace_root=_workspace_root(context),
            images=arguments.get("images"),
            model=arguments.get("model"),
            provider_config_id=arguments.get("provider_config_id"),
            path=arguments.get("path"),
            size=str(arguments.get("size") or "1024x1024"),
            settings=context.settings,
            db=context.db,
            tenant_id=context.auth.tenant_id,
            user_id=context.auth.user_id,
        )
    except (MediaGenError, WorkspacePathError) as exc:
        return {
            "status": "error",
            "error_code": getattr(exc, "code", "MEDIA_PATH_ERROR"),
            "error": getattr(exc, "message", str(exc)),
            "message": getattr(exc, "message", str(exc)),
        }
    except (
        Exception
    ):  # noqa: BLE001 - malformed provider replies must not fail the whole chat stream.
        logger.exception("DeepSpace image generation tool failed unexpectedly")
        return {
            "status": "error",
            "error_code": "IMAGE_INTERNAL_ERROR",
            "error": "Image generation failed unexpectedly. Check the backend log for the request error.",
        }


async def _generate_video(arguments: dict[str, Any], context: ToolContext) -> dict[str, Any]:
    try:
        return await generate_video(
            str(arguments["prompt"]),
            workspace_root=_workspace_root(context),
            start=arguments.get("start"),
            end=arguments.get("end"),
            references=arguments.get("references"),
            duration=arguments.get("duration"),
            aspect=arguments.get("aspect"),
            resolution=arguments.get("resolution"),
            sound=arguments.get("sound"),
            model=arguments.get("model"),
            provider_config_id=arguments.get("provider_config_id"),
            path=arguments.get("path"),
            settings=context.settings,
            db=context.db,
            tenant_id=context.auth.tenant_id,
            user_id=context.auth.user_id,
        )
    except (MediaGenError, WorkspacePathError) as exc:
        return {
            "status": "error",
            "error_code": getattr(exc, "code", "MEDIA_PATH_ERROR"),
            "error": getattr(exc, "message", str(exc)),
            "message": getattr(exc, "message", str(exc)),
        }
    except (
        Exception
    ):  # noqa: BLE001 - malformed provider replies must not fail the whole chat stream.
        logger.exception("DeepSpace video generation tool failed unexpectedly")
        return {
            "status": "error",
            "error_code": "VIDEO_INTERNAL_ERROR",
            "error": "Video generation failed unexpectedly. Check the backend log for the request error.",
        }


MEDIA_GEN_TOOLS: list[NativeToolSpec] = [
    define_native_tool(
        name="media_models",
        description=(
            "List every configured image and video model grouped by provider. Use this before "
            "generation when the user requests a specific provider or model, then pass the "
            "matching provider_config_id and one of that provider's listed models."
        ),
        properties={},
        required=[],
        arguments_model=ToolArguments,
        mode="read",
        handler=_list_media_models,
    ),
    define_native_tool(
        name="generate_image",
        description=(
            "Generate a new image or edit existing reference images and save the result "
            "inside the workspace. Only call when the user explicitly asks to create or edit an image."
        ),
        properties={
            "prompt": string_property(
                "Detailed description of the image to generate or edit.",
                min_length=1,
                max_length=10_000,
            ),
            "images": array_property(
                "Optional workspace-relative paths to reference/source images.",
                max_items=8,
            ),
            "model": string_property(
                "Optional image model name from media provider settings.", max_length=200
            ),
            "provider_config_id": string_property(
                "Provider configuration ID when choosing a specific provider.", max_length=64
            ),
            "path": string_property(
                "Optional workspace-relative output path (defaults to .deepspace/generated/...).",
                max_length=1_024,
            ),
            "size": string_property("Image dimensions such as 1024x1024.", max_length=32),
        },
        required=["prompt"],
        arguments_model=GenerateImageArguments,
        mode="write",
        handler=_generate_image,
        deadline_seconds=240,
    ),
    define_native_tool(
        name="generate_video",
        description=(
            "Generate a video from a prompt, optionally using workspace image files as "
            "opening/ending frames or references, and save it inside the workspace."
        ),
        properties={
            "prompt": string_property(
                "Detailed description of the video subject, action, camera, and style.",
                min_length=1,
                max_length=10_000,
            ),
            "start": string_property(
                "Optional workspace-relative opening image path.", max_length=1_024
            ),
            "end": string_property(
                "Optional workspace-relative ending image path (Gemini-compatible adapters only).",
                max_length=1_024,
            ),
            "references": array_property(
                "Optional workspace-relative reference image paths.", max_items=8
            ),
            "duration": integer_property("Duration in seconds.", minimum=1, maximum=120),
            "aspect": string_property('Aspect ratio such as "16:9" or "9:16".', max_length=16),
            "resolution": string_property('Resolution such as "720p" or "1080p".', max_length=16),
            "sound": boolean_property(
                "Request audio (true). Silent output (false) is rejected unless a future provider adapter explicitly supports it."
            ),
            "model": string_property(
                "Optional video model name from media provider settings.", max_length=200
            ),
            "provider_config_id": string_property(
                "Provider configuration ID when choosing a specific provider.", max_length=64
            ),
            "path": string_property(
                "Optional workspace-relative output path (defaults to .deepspace/generated/...mp4).",
                max_length=1_024,
            ),
        },
        required=["prompt"],
        arguments_model=GenerateVideoArguments,
        mode="write",
        handler=_generate_video,
        deadline_seconds=VIDEO_DEADLINE_SECONDS,
    ),
]

__all__ = [
    "MEDIA_GEN_TOOLS",
    "GenerateImageArguments",
    "GenerateVideoArguments",
]
