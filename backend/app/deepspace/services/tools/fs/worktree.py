"""Git worktree isolation tools for DeepSpace."""

from __future__ import annotations

from pathlib import Path
from typing import Any

from pydantic import Field

from app.deepspace.services.permissions.tool_registry import ToolArguments
from app.deepspace.services.tools._base import (
    NativeToolSpec,
    ToolContext,
    boolean_property,
    define_native_tool,
    string_property,
)
from app.deepspace.services.workspace.core.workspace_root import workspace_root_for
from app.deepspace.services.workspace.core.worktree import (
    WorktreeError,
    create_worktree,
    list_worktrees,
    remove_worktree,
)


class WorktreeCreateArguments(ToolArguments):
    """Create an isolated git worktree for parallel or risky edits."""

    name: str | None = Field(default=None, max_length=64)
    base_ref: str | None = Field(default=None, max_length=128)


class WorktreeListArguments(ToolArguments):
    """List git worktrees associated with the current workspace repository."""


class WorktreeRemoveArguments(ToolArguments):
    """Remove a DeepSpace-managed isolated git worktree."""

    directory: str = Field(min_length=1, max_length=1_024)
    force: bool = False


def _workspace_path(context: ToolContext) -> Path:
    if context.workspace_root is not None:
        return context.workspace_root
    return workspace_root_for(
        context.settings,
        context.auth.tenant_id,
        context.auth.user_id,
        getattr(context, "workspace_id", None),
    )


async def _worktree_create(arguments: dict[str, Any], context: ToolContext) -> dict[str, Any]:
    try:
        info = create_worktree(
            _workspace_path(context),
            name=arguments.get("name"),
            base_ref=arguments.get("base_ref"),
            settings=context.settings,
        )
        return {"status": "ok", "worktree": info.to_dict()}
    except WorktreeError as exc:
        return {"status": "error", "error_code": exc.code, "message": exc.message}


async def _worktree_list(arguments: dict[str, Any], context: ToolContext) -> dict[str, Any]:
    del arguments
    try:
        worktrees = list_worktrees(_workspace_path(context), settings=context.settings)
        return {"status": "ok", "worktrees": worktrees, "count": len(worktrees)}
    except WorktreeError as exc:
        return {"status": "error", "error_code": exc.code, "message": exc.message}


async def _worktree_remove(arguments: dict[str, Any], context: ToolContext) -> dict[str, Any]:
    try:
        result = remove_worktree(
            _workspace_path(context),
            directory=str(arguments["directory"]),
            force=bool(arguments.get("force", False)),
            settings=context.settings,
        )
        return {"status": "ok", **result}
    except WorktreeError as exc:
        return {"status": "error", "error_code": exc.code, "message": exc.message}


WORKTREE_TOOLS: list[NativeToolSpec] = [
    define_native_tool(
        name="worktree_create",
        description=(
            "Create an isolated git worktree directory and branch for the active "
            "workspace repository so risky or parallel edits do not touch the main tree."
        ),
        properties={
            "name": string_property(
                "Optional short name for the worktree and branch.", max_length=64
            ),
            "base_ref": string_property(
                "Optional git ref or commit to branch from (defaults to HEAD).", max_length=128
            ),
        },
        arguments_model=WorktreeCreateArguments,
        mode="write",
        handler=_worktree_create,
    ),
    define_native_tool(
        name="worktree_list",
        description="List git worktrees for the active workspace repository.",
        properties={},
        arguments_model=WorktreeListArguments,
        mode="read",
        handler=_worktree_list,
    ),
    define_native_tool(
        name="worktree_remove",
        description="Remove a DeepSpace-managed isolated git worktree directory.",
        properties={
            "directory": string_property(
                "Absolute path of the managed worktree directory to remove.",
                min_length=1,
                max_length=1_024,
            ),
            "force": boolean_property(
                "Force removal even if the worktree has uncommitted changes."
            ),
        },
        required=["directory"],
        arguments_model=WorktreeRemoveArguments,
        mode="write",
        handler=_worktree_remove,
    ),
]

__all__ = [
    "WORKTREE_TOOLS",
    "WorktreeCreateArguments",
    "WorktreeListArguments",
    "WorktreeRemoveArguments",
]
