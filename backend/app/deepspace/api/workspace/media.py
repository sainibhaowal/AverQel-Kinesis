"""API routes for DeepSpace image and video generation."""

from __future__ import annotations

from pathlib import Path
from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.auth.dependencies import AuthContext, get_auth_context
from app.auth.rbac import require_permissions
from app.core.config import Settings, get_settings
from app.deepspace.services.integrations.media.media_gen import (
    MediaGenError,
    generate_image,
    generate_video,
    get_media_generation_status,
)
from app.deepspace.services.workspace.core.workspace_root import (
    WorkspacePathError,
    workspace_root_for,
)
from app.platform.database.session import get_db

router = APIRouter(prefix="/deepspace/media", tags=["deepspace-media"])


class ImageGenerateRequest(BaseModel):
    prompt: str = Field(min_length=1, max_length=10_000)
    workspace_id: str | None = Field(default=None, max_length=128)
    images: list[str] | None = Field(default=None, max_length=8)
    model: str | None = Field(default=None, max_length=200)
    provider_config_id: str | None = Field(default=None, max_length=64)
    path: str | None = Field(default=None, max_length=1_024)
    size: str = Field(default="1024x1024", max_length=32)


class VideoGenerateRequest(BaseModel):
    prompt: str = Field(min_length=1, max_length=10_000)
    workspace_id: str | None = Field(default=None, max_length=128)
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


def _resolve_root(
    db: Session, auth: AuthContext, settings: Settings, workspace_id: str | None
) -> Path:
    del db  # Workspace ownership and custom-path validation are handled by workspace_root_for.
    return workspace_root_for(settings, auth.tenant_id, auth.user_id, workspace_id)


@router.get("/status")
def media_status(
    auth: Annotated[AuthContext, Depends(get_auth_context)],
    _perm: Annotated[None, Depends(require_permissions("conversations:read"))],
    settings: Annotated[Settings, Depends(get_settings)],
    db: Annotated[Session, Depends(get_db)],
) -> dict[str, Any]:
    """Return image and video generation provider availability."""
    return get_media_generation_status(
        settings, db=db, tenant_id=auth.tenant_id, user_id=auth.user_id
    )


@router.post("/image")
async def media_generate_image(
    body: ImageGenerateRequest,
    auth: Annotated[AuthContext, Depends(get_auth_context)],
    _perm: Annotated[None, Depends(require_permissions("conversations:write"))],
    db: Annotated[Session, Depends(get_db)],
    settings: Annotated[Settings, Depends(get_settings)],
) -> dict[str, Any]:
    """Generate an image and save it in the active workspace."""
    root = _resolve_root(db, auth, settings, body.workspace_id)
    try:
        return await generate_image(
            body.prompt,
            workspace_root=root,
            images=body.images,
            model=body.model,
            provider_config_id=body.provider_config_id,
            path=body.path,
            size=body.size,
            settings=settings,
            db=db,
            tenant_id=auth.tenant_id,
            user_id=auth.user_id,
        )
    except (MediaGenError, WorkspacePathError) as exc:
        raise HTTPException(
            status_code=getattr(exc, "status_code", 400),
            detail={
                "error_code": getattr(exc, "code", "MEDIA_PATH_INVALID"),
                "message": getattr(exc, "message", str(exc)),
            },
        ) from exc


@router.post("/video")
async def media_generate_video(
    body: VideoGenerateRequest,
    auth: Annotated[AuthContext, Depends(get_auth_context)],
    _perm: Annotated[None, Depends(require_permissions("conversations:write"))],
    db: Annotated[Session, Depends(get_db)],
    settings: Annotated[Settings, Depends(get_settings)],
) -> dict[str, Any]:
    """Generate a video and save it in the active workspace."""
    root = _resolve_root(db, auth, settings, body.workspace_id)
    try:
        return await generate_video(
            body.prompt,
            workspace_root=root,
            start=body.start,
            end=body.end,
            references=body.references,
            duration=body.duration,
            aspect=body.aspect,
            resolution=body.resolution,
            sound=body.sound,
            model=body.model,
            provider_config_id=body.provider_config_id,
            path=body.path,
            settings=settings,
            db=db,
            tenant_id=auth.tenant_id,
            user_id=auth.user_id,
        )
    except (MediaGenError, WorkspacePathError) as exc:
        raise HTTPException(
            status_code=getattr(exc, "status_code", 400),
            detail={
                "error_code": getattr(exc, "code", "MEDIA_PATH_INVALID"),
                "message": getattr(exc, "message", str(exc)),
            },
        ) from exc
