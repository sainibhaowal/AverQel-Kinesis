"""API routes for DeepSpace isolated git worktrees."""

from __future__ import annotations

from pathlib import Path
from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException, Query, status
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.auth.dependencies import AuthContext, get_auth_context
from app.auth.rbac import require_permissions
from app.core.config import Settings, get_settings
from app.deepspace.services.workspace.core.workspace_root import workspace_root_for
from app.deepspace.services.workspace.core.worktree import (
    WorktreeError,
    create_worktree,
    list_worktrees,
    remove_worktree,
)
from app.platform.database.session import get_db

router = APIRouter(prefix="/deepspace/worktrees", tags=["deepspace-worktrees"])


class WorktreeCreateRequest(BaseModel):
    workspace_id: str | None = Field(default=None, max_length=128)
    name: str | None = Field(default=None, max_length=64)
    base_ref: str | None = Field(default=None, max_length=128)


def _resolve_workspace_root(
    db: Session,
    auth: AuthContext,
    settings: Settings,
    workspace_id: str | None,
) -> Path:
    del db
    return workspace_root_for(
        settings,
        auth.tenant_id,
        auth.user_id,
        workspace_id,
    )


@router.get("")
def get_worktrees(
    auth: Annotated[AuthContext, Depends(get_auth_context)],
    _perm: Annotated[None, Depends(require_permissions("conversations:read"))],
    db: Annotated[Session, Depends(get_db)],
    settings: Annotated[Settings, Depends(get_settings)],
    workspace_id: str | None = Query(default=None),
) -> dict[str, Any]:
    """List git worktrees for the user's active or specified workspace."""
    root = _resolve_workspace_root(db, auth, settings, workspace_id)
    try:
        items = list_worktrees(root, settings=settings)
    except WorktreeError as exc:
        if exc.code == "WORKSPACE_NOT_GIT_REPOSITORY":
            return {"worktrees": [], "is_git_repo": False, "message": exc.message}
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=exc.message) from exc
    return {"worktrees": items, "is_git_repo": True}


@router.post("", status_code=status.HTTP_201_CREATED)
def post_worktree(
    body: WorktreeCreateRequest,
    auth: Annotated[AuthContext, Depends(get_auth_context)],
    _perm: Annotated[None, Depends(require_permissions("conversations:write"))],
    db: Annotated[Session, Depends(get_db)],
    settings: Annotated[Settings, Depends(get_settings)],
) -> dict[str, Any]:
    """Create a new isolated git worktree for the specified workspace."""
    root = _resolve_workspace_root(db, auth, settings, body.workspace_id)
    try:
        info = create_worktree(
            root,
            name=body.name,
            base_ref=body.base_ref,
            settings=settings,
        )
    except WorktreeError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=exc.message) from exc
    return {"worktree": info.to_dict()}


@router.delete("")
def delete_worktree(
    auth: Annotated[AuthContext, Depends(get_auth_context)],
    _perm: Annotated[None, Depends(require_permissions("conversations:write"))],
    db: Annotated[Session, Depends(get_db)],
    settings: Annotated[Settings, Depends(get_settings)],
    directory: str = Query(..., min_length=1),
    workspace_id: str | None = Query(default=None),
    force: bool = Query(default=False),
) -> dict[str, Any]:
    """Remove a DeepSpace-managed isolated git worktree."""
    root = _resolve_workspace_root(db, auth, settings, workspace_id)
    try:
        result = remove_worktree(root, directory=directory, force=force, settings=settings)
    except WorktreeError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=exc.message) from exc
    return result
