"""The workspace panel routes for DeepSpace.

The panel shows the conversation's workspace, its live terminal sessions,
and an in-app browser.  Every route here is scoped to the tenant and the
user the request belongs to, and every path it reads or writes is resolved
inside that workspace, so a request can never reach another workspace.

An account owns a default workspace and may own named workspaces beside it.
The routes here list those workspaces, create one, and record which of them
one conversation works in.
"""

from __future__ import annotations

import asyncio
import contextlib
import json
import logging
import os
import re
import shutil
import uuid
from pathlib import Path, PurePosixPath, PureWindowsPath
from typing import Any

from fastapi import (
    APIRouter,
    Depends,
    HTTPException,
    Query,
    Request,
    WebSocket,
    WebSocketDisconnect,
)
from fastapi.responses import FileResponse, PlainTextResponse, StreamingResponse
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.auth.dependencies import AuthContext, get_auth_context
from app.auth.rbac import require_permissions
from app.core.config import Settings, get_settings
from app.core.errors import ApiError
from app.deepspace.api.chats import (
    _authenticate_websocket_auth_context,
    _require_websocket_permissions,
)
from app.deepspace.services.library_storage import read_archive_entry, safe_archive_entries
from app.deepspace.services.sandbox_mode import SandboxModeService
from app.deepspace.services.settings_forms import (
    SettingsFormsService,
    SettingsNamespace,
)
from app.deepspace.services.terminals import (
    SandboxUnavailableError,
    ShellUnavailableError,
    TerminalError,
    TerminalLimitError,
    TerminalNotFoundError,
    available_shells,
    default_shell,
    signal_number,
    terminal_manager,
)
from app.deepspace.services.tools.workflow import WORKFLOWS_DIRECTORY, _workflow_steps
from app.deepspace.services.workspace_activity import (
    activities_as_dict,
    activity_summary,
    close_workspace_terminals,
    workspace_activities,
)
from app.deepspace.services.workspace_root import (
    DEFAULT_WORKSPACE_ID,
    WorkspaceUnavailableError,
    workspace_root_for,
)
from app.deepspace.services.workspace_snapshot import (
    BINARY_PROBE_BYTES,
    mime_type_for_path,
)
from app.deepspace.services.workspaces import (
    DuplicateWorkspaceError,
    InvalidWorkspaceNameError,
    UnknownWorkspaceError,
    WorkspaceSelectionService,
    conversations_in_workspace,
    create_workspace,
    delete_workspace,
    find_workspace,
    list_workspaces,
    move_workspace,
    rename_workspace,
    workspace_projects,
)
from app.ingestion.services.extractors.router import ExtractorRouter
from app.platform.database.session import SessionLocal, get_db

router = APIRouter(prefix="/deepspace/chats", tags=["deepspace-workspace"])
logger = logging.getLogger(__name__)

#: The directories the file listing never walks into.
SKIPPED_DIRECTORIES = frozenset(
    {
        ".git",
        "node_modules",
        "__pycache__",
        ".venv",
        "venv",
        "dist",
        "build",
        ".next",
        ".deepspace-tmp",
    }
)

#: The largest file the panel reads.
MAX_FILE_BYTES = 512_000

#: The largest workspace file streamed through the raw preview/download route.
MAX_RAW_FILE_BYTES = 50 * 1024 * 1024


class TerminalPreferencesRequest(BaseModel):
    """The complete, non-sensitive terminal preference record."""

    default_shell: str | None = Field(default=None, pattern=r"^(bash|pwsh|cmd)$")
    rows: int = Field(default=40, ge=10, le=200)
    columns: int = Field(default=160, ge=20, le=400)


class WorkspaceCopyRequest(BaseModel):
    """One workspace entry to copy into a workspace directory."""

    source_path: str = Field(min_length=1, max_length=1024)
    destination_directory: str = Field(default="", max_length=1024)


class WorkspaceRenameRequest(BaseModel):
    """One workspace entry and its new sibling name."""

    path: str = Field(min_length=1, max_length=1024)
    new_name: str = Field(min_length=1, max_length=255)


class WorkspaceDeleteRequest(BaseModel):
    """One workspace entry to remove."""

    path: str = Field(min_length=1, max_length=1024)


def _terminal_preferences_store(request: Request):
    """Return the initialized storage-domain consumer or a service error."""
    store = getattr(request.app.state, "deepspace_terminal_preferences", None)
    if store is None:
        raise HTTPException(
            status_code=503,
            detail="Persistent terminal preferences are unavailable.",
        )
    return store


@router.get(
    "/terminal-preferences",
    dependencies=[Depends(require_permissions("queries:run"))],
)
async def get_terminal_preferences(
    request: Request,
    auth: AuthContext = Depends(get_auth_context),
) -> dict[str, Any]:
    """Return terminal preferences belonging only to the authenticated user."""
    preferences = await _terminal_preferences_store(request).get(auth)
    return preferences.as_dict()


@router.put(
    "/terminal-preferences",
    dependencies=[Depends(require_permissions("queries:run"))],
)
async def put_terminal_preferences(
    payload: TerminalPreferencesRequest,
    request: Request,
    auth: AuthContext = Depends(get_auth_context),
) -> dict[str, Any]:
    """Persist the authenticated user's default shell and terminal dimensions."""
    store = _terminal_preferences_store(request)
    if payload.default_shell is not None and payload.default_shell not in available_shells():
        raise HTTPException(status_code=422, detail="That shell is not available on this host.")
    try:
        preferences = await store.put(
            auth,
            default_shell=payload.default_shell,  # type: ignore[arg-type]
            rows=payload.rows,
            columns=payload.columns,
        )
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    return preferences.as_dict()


def _require_terminal_enabled(settings: Settings) -> None:
    """Refuse terminal routes when the deployment disables terminal sessions."""
    if not bool(getattr(settings, "deepspace_terminal_enabled", True)):
        raise ApiError(
            code="TERMINAL_DISABLED",
            message="Persistent terminal sessions are disabled by this deployment.",
            status_code=503,
        )


#: The largest number of entries one listing returns.
MAX_ENTRIES = 500


def _workspace(settings: Settings, auth: AuthContext) -> Path:
    """Return the caller's default workspace root.

    Args:
        settings: The deployment settings.
        auth: The authenticated caller.

    Returns:
        The workspace root.

    Raises:
        HTTPException: When the deployment has no workspace.
    """
    try:
        return workspace_root_for(settings, auth.tenant_id, auth.user_id)
    except WorkspaceUnavailableError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc


def _conversation_workspace(
    settings: Settings,
    auth: AuthContext,
    conversation_id: uuid.UUID,
    db: Session,
) -> Path:
    """Return the root of the workspace one conversation works in.

    The workspace a conversation selected is a per-conversation state, so
    the conversation's own choice decides and the account's default
    workspace is only the default.  A selection that cannot be read leaves
    the conversation on the default workspace.

    Args:
        settings: The deployment settings.
        auth: The authenticated caller.
        conversation_id: The conversation the request belongs to.
        db: The database session.

    Returns:
        The workspace root.

    Raises:
        HTTPException: When the deployment has no workspace.
    """
    try:
        workspace_id = WorkspaceSelectionService(db).effective_workspace(
            tenant_id=auth.tenant_id,
            user_id=auth.user_id,
            conversation_id=conversation_id,
        )
        return workspace_root_for(settings, auth.tenant_id, auth.user_id, workspace_id)
    except WorkspaceUnavailableError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except Exception:  # noqa: BLE001
        # A selection that cannot be read must not move the boundary, so the
        # account's default workspace stands.
        return _workspace(settings, auth)


def _resolve_within(root: Path, relative: str) -> Path:
    """Resolve one workspace-relative path inside the workspace.

    Args:
        root: The workspace root.
        relative: The relative path.

    Returns:
        The resolved path.

    Raises:
        HTTPException: When the path escapes the workspace.
    """
    candidate = (root / relative).resolve() if relative else root.resolve()
    try:
        candidate.relative_to(root.resolve())
    except ValueError as exc:
        raise HTTPException(status_code=400, detail="That path is outside the workspace.") from exc
    return candidate


def _workspace_mutation_path(root: Path, relative: str, *, allow_root: bool = False) -> Path:
    """Resolve a workspace-relative mutation path without following symlinks."""
    normalized = str(relative or "").replace("\\", "/")
    if not normalized:
        if allow_root:
            return root.resolve()
        raise HTTPException(status_code=400, detail="A workspace entry path is required.")
    if "\x00" in normalized:
        raise HTTPException(status_code=400, detail="That workspace path is not valid.")
    parsed = PurePosixPath(normalized)
    windows_path = PureWindowsPath(normalized)
    if (
        parsed.is_absolute()
        or windows_path.drive
        or windows_path.is_absolute()
        or any(part in {".", ".."} for part in parsed.parts)
    ):
        raise HTTPException(status_code=400, detail="That workspace path is not valid.")

    workspace_root = root.resolve()
    candidate = workspace_root.joinpath(*parsed.parts)
    current = workspace_root
    for part in parsed.parts:
        current = current / part
        if current.is_symlink():
            raise HTTPException(
                status_code=400, detail="Workspace actions do not follow symbolic links."
            )
    try:
        candidate.resolve(strict=True).relative_to(workspace_root)
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail="That workspace entry does not exist.") from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail="That path is outside the workspace.") from exc
    return candidate


def _reject_tree_symlinks(path: Path) -> None:
    """Refuse copying a directory tree containing symbolic links."""
    for current, directories, files in os.walk(path, followlinks=False):
        for name in [*directories, *files]:
            if (Path(current) / name).is_symlink():
                raise HTTPException(
                    status_code=400,
                    detail="Folders containing symbolic links cannot be copied from the workspace panel.",
                )


def _available_copy_target(source: Path, destination_directory: Path) -> Path:
    """Choose a non-overwriting sibling name for a pasted workspace entry."""
    suffix = source.suffix if source.is_file() else ""
    stem = source.name[: -len(suffix)] if suffix else source.name
    for number in range(1, 10_000):
        label = "copy" if number == 1 else f"copy {number}"
        candidate = destination_directory / f"{stem} ({label}){suffix}"
        if not candidate.exists():
            return candidate
    raise HTTPException(status_code=409, detail="Could not find an available name for this copy.")


def _copy_workspace_entry(source: Path, destination_directory: Path) -> Path:
    """Copy one file or folder to a unique destination without following links."""
    if not source.is_file() and not source.is_dir():
        raise HTTPException(status_code=400, detail="Only files and folders can be copied.")
    if not destination_directory.is_dir():
        raise HTTPException(status_code=400, detail="The paste destination must be a folder.")
    if source.is_dir() and destination_directory.is_relative_to(source):
        raise HTTPException(status_code=400, detail="A folder cannot be copied into itself.")
    if source.is_dir():
        _reject_tree_symlinks(source)

    destination = _available_copy_target(source, destination_directory)
    try:
        if source.is_dir():
            shutil.copytree(source, destination, symlinks=False)
        else:
            # Exclusive creation prevents a concurrent paste from overwriting data.
            with source.open("rb") as source_file, destination.open("xb") as destination_file:
                shutil.copyfileobj(source_file, destination_file)
            shutil.copystat(source, destination, follow_symlinks=False)
    except FileExistsError as exc:
        raise HTTPException(
            status_code=409, detail="A file with that copy name already exists."
        ) from exc
    except OSError as exc:
        if destination.is_dir():
            shutil.rmtree(destination, ignore_errors=True)
        elif destination.exists():
            destination.unlink(missing_ok=True)
        raise HTTPException(
            status_code=409, detail="The workspace entry could not be copied."
        ) from exc
    return destination


def _require_valid_workspace_name(name: str) -> str:
    """Validate one new file or folder name without allowing path components."""
    normalized = name.strip()
    if (
        not normalized
        or normalized in {".", ".."}
        or "/" in normalized
        or "\\" in normalized
        or "\x00" in normalized
    ):
        raise HTTPException(status_code=400, detail="Enter a valid file or folder name.")
    return normalized


#: The largest workflow document one write may store, in characters.
MAX_WORKFLOW_DOCUMENT_CHARS = 200_000

#: The characters one workflow name may hold.
_WORKFLOW_NAME_PATTERN = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_-]{0,119}$")


def _workflow_directory(root: Path) -> Path:
    """Return the directory one workspace keeps its workflow documents in."""
    return root / ".averqel" / "workflows"


def _workflow_document_path(root: Path, name: str) -> Path:
    """Resolve one workflow document inside the workspace.

    Args:
        root: The workspace root.
        name: The workflow's name.

    Returns:
        The document's path.

    Raises:
        HTTPException: When the name is not a safe workflow name.
    """
    if not _WORKFLOW_NAME_PATTERN.match(name):
        raise HTTPException(
            status_code=400,
            detail="A workflow name may hold only letters, digits, dashes, and underscores.",
        )
    directory = _workflow_directory(root)
    target = (directory / f"{name}.json").resolve()
    try:
        target.relative_to(directory.resolve())
    except ValueError as exc:
        raise HTTPException(status_code=400, detail="That workflow name is not valid.") from exc
    return target


def _read_workflow_document(path: Path) -> dict[str, Any] | None:
    """Read one workflow document, or None when it is not a JSON object."""
    try:
        raw = path.read_text(encoding="utf-8", errors="replace")[:MAX_WORKFLOW_DOCUMENT_CHARS]
        parsed = json.loads(raw)
    except (OSError, TypeError, ValueError):
        return None
    return parsed if isinstance(parsed, dict) else None


def _require_workspace_write(
    settings: Settings,
    auth: AuthContext,
    conversation_id: uuid.UUID,
    db: Session,
) -> None:
    """Refuse a workspace write when the conversation may only read.

    A conversation in read-only mode may read workspace files but may not
    change them, so panel writes follow the same boundary as workspace tools.

    Raises:
        HTTPException: When the conversation runs in read-only mode.
    """
    mode = SandboxModeService(db).effective_mode(
        tenant_id=auth.tenant_id,
        user_id=auth.user_id,
        conversation_id=conversation_id,
        deployment_default=str(getattr(settings, "deepspace_permission_mode", "workspace-write")),
    )
    if mode == "read-only":
        raise HTTPException(
            status_code=403,
            detail="This conversation is in read-only mode, so workspace files cannot be changed.",
        )


def _language_for(path: Path) -> str | None:
    """Return the language a file is written in.

    Args:
        path: The file's path.

    Returns:
        The language name, or None when it is not known.
    """
    names = {
        ".py": "python",
        ".ts": "typescript",
        ".tsx": "typescript",
        ".js": "javascript",
        ".jsx": "javascript",
        ".rs": "rust",
        ".go": "go",
        ".java": "java",
        ".kt": "kotlin",
        ".c": "c",
        ".h": "c",
        ".cpp": "cpp",
        ".cs": "csharp",
        ".rb": "ruby",
        ".php": "php",
        ".sh": "shell",
        ".sql": "sql",
        ".md": "markdown",
        ".json": "json",
        ".yaml": "yaml",
        ".yml": "yaml",
        ".toml": "toml",
        ".html": "html",
        ".htm": "html",
        ".css": "css",
        ".svg": "xml",
        ".xml": "xml",
        ".csv": "csv",
        ".tsv": "tsv",
    }
    return names.get(path.suffix.lower())


def _best_effort_preview_text(
    target: Path,
    *,
    content_type: str,
    size_bytes: int,
    auth: AuthContext,
    settings: Settings,
) -> str:
    """Extract bounded text for binary document previews without blocking raw access."""
    if size_bytes > MAX_RAW_FILE_BYTES:
        return ""
    try:
        payload = target.read_bytes()
        result = ExtractorRouter(settings).extract(
            filename=target.name,
            content_type=content_type,
            payload=payload,
            tenant_id=auth.tenant_id,
        )
    except Exception:  # noqa: BLE001 - preview extraction must never block file access
        return ""
    return str(result.text or "")[:MAX_FILE_BYTES]


@router.get(
    "/workspaces",
    dependencies=[Depends(require_permissions("queries:run"))],
)
def list_caller_workspaces(
    auth: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> dict[str, Any]:
    """List the workspaces the caller owns."""
    try:
        workspaces = list_workspaces(settings, auth.tenant_id, auth.user_id)
    except WorkspaceUnavailableError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    return {
        "workspaces": [workspace.as_dict() for workspace in workspaces],
        "default": DEFAULT_WORKSPACE_ID,
    }


@router.post(
    "/workspaces",
    dependencies=[Depends(require_permissions("queries:run"))],
)
def create_caller_workspace(
    payload: dict[str, Any],
    auth: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> dict[str, Any]:
    """Create one named workspace for the caller."""
    name = str(payload.get("name") or "")
    path = str(payload.get("path") or "").strip() or None
    try:
        workspace = create_workspace(settings, auth.tenant_id, auth.user_id, name, path=path)
    except InvalidWorkspaceNameError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except DuplicateWorkspaceError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except WorkspaceUnavailableError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    return workspace.as_dict()


@router.get(
    "/workspaces/projects",
    dependencies=[Depends(require_permissions("queries:run"))],
)
def list_workspace_projects(
    auth: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> dict[str, Any]:
    """List the projects and the conversations grouped under each one."""
    try:
        return workspace_projects(db, settings, auth.tenant_id, auth.user_id)
    except WorkspaceUnavailableError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc


@router.put(
    "/workspaces/{workspace_id}/order",
    dependencies=[Depends(require_permissions("queries:run"))],
)
def move_caller_workspace(
    workspace_id: str,
    payload: dict[str, Any],
    auth: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> dict[str, Any]:
    """Move one workspace before another in the user's order."""
    if workspace_id == DEFAULT_WORKSPACE_ID:
        raise HTTPException(status_code=400, detail="The default workspace keeps its place.")
    raw_before = payload.get("before")
    before_id = str(raw_before).strip() if isinstance(raw_before, str) else None
    if before_id == DEFAULT_WORKSPACE_ID:
        before_id = None
    try:
        workspaces = move_workspace(
            settings,
            auth.tenant_id,
            auth.user_id,
            workspace_id,
            before_id,
        )
    except UnknownWorkspaceError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except WorkspaceUnavailableError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    return {
        "workspaces": [workspace.as_dict() for workspace in workspaces],
        "default": DEFAULT_WORKSPACE_ID,
    }


@router.put(
    "/workspaces/{workspace_id}/sessions/order",
    dependencies=[Depends(require_permissions("queries:run"))],
)
def order_workspace_sessions(
    workspace_id: str,
    payload: dict[str, Any],
    auth: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> dict[str, Any]:
    """Replace the session order of one workspace."""
    workspace = find_workspace(settings, auth.tenant_id, auth.user_id, workspace_id)
    if workspace is None:
        raise HTTPException(status_code=404, detail="No such workspace exists.")
    conversation_ids = _validated_session_order(
        db,
        auth=auth,
        workspace_id=workspace_id,
        values=payload.get("conversation_ids"),
    )
    from app.deepspace.services.workspace_registry_db import get_registry_service

    registry = get_registry_service(db, settings, auth.tenant_id, auth.user_id)
    stored = registry.order_sessions(
        uuid.UUID(workspace_id), [uuid.UUID(cid) for cid in conversation_ids]
    )
    return {"workspace": workspace_id, "conversation_ids": stored}


@router.put(
    "/workspaces/{workspace_id}/sessions/{conversation_id}/order",
    dependencies=[Depends(require_permissions("queries:run"))],
)
def move_workspace_session(
    workspace_id: str,
    conversation_id: str,
    payload: dict[str, Any],
    auth: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> dict[str, Any]:
    """Move one conversation before another inside its workspace."""
    workspace = find_workspace(settings, auth.tenant_id, auth.user_id, workspace_id)
    if workspace is None:
        raise HTTPException(status_code=404, detail="No such workspace exists.")
    allowed = {
        str(item)
        for item in conversations_in_workspace(
            db,
            tenant_id=auth.tenant_id,
            user_id=auth.user_id,
            workspace_id=workspace_id,
        )
    }
    try:
        session_id = str(uuid.UUID(conversation_id))
    except ValueError as exc:
        raise HTTPException(status_code=400, detail="No such conversation.") from exc
    if session_id not in allowed:
        raise HTTPException(
            status_code=400, detail="That conversation does not work in this workspace."
        )
    raw_before = payload.get("before")
    before_id: str | None = None
    if isinstance(raw_before, str) and raw_before.strip():
        try:
            before_id = str(uuid.UUID(raw_before.strip()))
        except ValueError as exc:
            raise HTTPException(status_code=400, detail="No such conversation.") from exc
        if before_id not in allowed:
            raise HTTPException(
                status_code=400, detail="That conversation does not work in this workspace."
            )
    from app.deepspace.services.workspace_registry_db import get_registry_service

    registry = get_registry_service(db, settings, auth.tenant_id, auth.user_id)
    stored = registry.insert_session(
        uuid.UUID(workspace_id),
        uuid.UUID(session_id),
        uuid.UUID(before_id) if before_id else None,
    )
    return {"workspace": workspace_id, "conversation_ids": stored}


@router.patch(
    "/workspaces/{workspace_id}",
    dependencies=[Depends(require_permissions("queries:run"))],
)
def rename_caller_workspace(
    workspace_id: str,
    payload: dict[str, Any],
    auth: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> dict[str, Any]:
    """Rename one named workspace without changing its identity."""
    if workspace_id == DEFAULT_WORKSPACE_ID:
        raise HTTPException(status_code=400, detail="The default workspace cannot be renamed.")
    try:
        workspace = rename_workspace(
            settings,
            auth.tenant_id,
            auth.user_id,
            workspace_id,
            str(payload.get("name") or ""),
        )
    except InvalidWorkspaceNameError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    except UnknownWorkspaceError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except DuplicateWorkspaceError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except WorkspaceUnavailableError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    return workspace.as_dict()


@router.delete(
    "/workspaces/{workspace_id}",
    dependencies=[Depends(require_permissions("queries:run"))],
)
async def delete_caller_workspace(
    workspace_id: str,
    stop_sessions: bool = Query(default=False),
    auth: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> dict[str, Any]:
    """Remove one named workspace after checking that no work is using it."""
    if workspace_id == DEFAULT_WORKSPACE_ID:
        raise HTTPException(status_code=400, detail="The default workspace cannot be deleted.")
    conversation_ids = conversations_in_workspace(
        db,
        tenant_id=auth.tenant_id,
        user_id=auth.user_id,
        workspace_id=workspace_id,
    )
    activities = workspace_activities(
        db,
        tenant_id=auth.tenant_id,
        user_id=auth.user_id,
        conversation_ids=conversation_ids,
    )
    if activities and stop_sessions:
        await close_workspace_terminals(
            tenant_id=auth.tenant_id,
            user_id=auth.user_id,
            conversation_ids=conversation_ids,
        )
        activities = workspace_activities(
            db,
            tenant_id=auth.tenant_id,
            user_id=auth.user_id,
            conversation_ids=conversation_ids,
            include_terminals=False,
        )
    if activities:
        raise ApiError(
            code="WORKSPACE_IN_USE",
            message=activity_summary(activities),
            status_code=409,
            details={"activities": activities_as_dict(activities)},
        )
    deleted = delete_workspace(settings, auth.tenant_id, auth.user_id, workspace_id)
    if not deleted:
        raise HTTPException(status_code=404, detail="No such workspace exists.")
    return {"deleted": True, "id": workspace_id}


def _validated_session_order(
    db: Session,
    *,
    auth: AuthContext,
    workspace_id: str,
    values: object,
) -> list[str]:
    """Validate a requested session order against current membership.

    Args:
        db: The database session.
        auth: The authenticated caller.
        workspace_id: The workspace whose order is requested.
        values: The candidate conversation identifiers.

    Returns:
        The canonical identifiers in the requested order.

    Raises:
        HTTPException: When the value is not a list, a value is not a
            conversation, or a conversation does not work in the workspace.
    """
    if not isinstance(values, list):
        raise HTTPException(
            status_code=400, detail="conversation_ids must be a list of conversation identifiers."
        )
    allowed = {
        str(item)
        for item in conversations_in_workspace(
            db,
            tenant_id=auth.tenant_id,
            user_id=auth.user_id,
            workspace_id=workspace_id,
        )
    }
    cleaned: list[str] = []
    for value in values:
        try:
            conversation_id = str(uuid.UUID(str(value)))
        except (TypeError, ValueError) as exc:
            raise HTTPException(status_code=400, detail="No such conversation.") from exc
        if conversation_id not in allowed:
            raise HTTPException(
                status_code=400, detail="That conversation does not work in this workspace."
            )
        if conversation_id not in cleaned:
            cleaned.append(conversation_id)
    return cleaned


@router.get(
    "/workspaces/browse",
    dependencies=[Depends(require_permissions("queries:run"))],
)
def browse_host_directories(
    path: str | None = Query(default=None),
    auth: AuthContext = Depends(get_auth_context),
) -> dict[str, Any]:
    """Browse host directory tree for the directory picker dialog."""
    del auth
    home = str(Path.home())
    target_str = path.strip() if path and path.strip() else home
    target = Path(target_str).expanduser().resolve()

    if not target.exists() or not target.is_dir():
        target = Path(home).resolve()

    # Ancestry crumbs from filesystem root to target
    crumbs: list[dict[str, Any]] = []
    current = target
    for parent in [current, *current.parents]:
        name = str(parent) if parent.parent == parent else parent.name
        crumbs.insert(0, {"name": name or str(parent), "path": str(parent), "hidden": False})

    entries: list[dict[str, Any]] = []
    truncated = False
    try:
        children = sorted(
            [c for c in target.iterdir() if c.is_dir()],
            key=lambda c: c.name.lower(),
        )
        for child in children:
            if len(entries) >= 500:
                truncated = True
                break
            entries.append(
                {
                    "name": child.name,
                    "path": str(child.resolve()),
                    "hidden": child.name.startswith("."),
                }
            )
    except OSError:
        pass

    return {
        "path": str(target),
        "home": home,
        "crumbs": crumbs,
        "entries": entries,
        "truncated": truncated,
    }


@router.post(
    "/workspaces/create-directory",
    dependencies=[Depends(require_permissions("queries:run"))],
)
def create_host_directory(
    payload: dict[str, Any],
    auth: AuthContext = Depends(get_auth_context),
) -> dict[str, Any]:
    """Create a new folder in a directory on the host."""
    del auth
    parent_str = str(payload.get("path") or "").strip()
    name = str(payload.get("name") or "").strip()
    if not parent_str:
        raise HTTPException(status_code=400, detail="A parent directory path is required.")
    if not name or name in {".", ".."} or "/" in name or "\\" in name:
        raise HTTPException(status_code=400, detail="Invalid directory name.")

    parent = Path(parent_str).expanduser().resolve()
    if not parent.is_dir():
        raise HTTPException(status_code=400, detail="Parent is not a directory.")

    target = parent / name
    if target.exists():
        raise HTTPException(status_code=409, detail=f"'{target}' already exists.")

    try:
        target.mkdir()
    except OSError as exc:
        raise HTTPException(status_code=409, detail=f"Could not create folder: {exc}") from exc

    return {"path": str(target)}


@router.get(
    "/{conversation_id}/workspace/tree",
    dependencies=[Depends(require_permissions("queries:run"))],
)
def list_workspace_tree(
    conversation_id: uuid.UUID,
    path: str = Query(default=""),
    auth: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> dict[str, Any]:
    """List one directory of the conversation's workspace."""
    root = _conversation_workspace(settings, auth, conversation_id, db)
    target = _resolve_within(root, path)
    if not target.exists():
        raise HTTPException(status_code=404, detail="That path does not exist in the workspace.")
    if target.is_file():
        return {
            "entries": [
                {
                    "name": target.name,
                    "path": str(target.relative_to(root.resolve())),
                    "kind": "file",
                    "size_bytes": target.stat().st_size,
                }
            ],
            "root": str(root.resolve()),
        }
    entries: list[dict[str, Any]] = []
    for child in sorted(target.iterdir(), key=lambda item: (item.is_file(), item.name.lower())):
        if child.name in SKIPPED_DIRECTORIES or child.name.startswith("."):
            continue
        try:
            uuid.UUID(child.name)
            continue
        except (ValueError, AttributeError):
            pass
        try:
            size = child.stat().st_size
        except OSError:
            size = 0
        entries.append(
            {
                "name": child.name,
                "path": str(child.relative_to(root.resolve())),
                "kind": "directory" if child.is_dir() else "file",
                "size_bytes": size,
            }
        )
        if len(entries) >= MAX_ENTRIES:
            break
    return {"entries": entries, "root": str(root.resolve())}


@router.post(
    "/{conversation_id}/workspace/copy",
    dependencies=[Depends(require_permissions("queries:run"))],
)
def copy_workspace_entry(
    conversation_id: uuid.UUID,
    payload: WorkspaceCopyRequest,
    auth: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> dict[str, Any]:
    """Copy one file or directory into a workspace directory without overwriting."""
    _require_workspace_write(settings, auth, conversation_id, db)
    root = _conversation_workspace(settings, auth, conversation_id, db)
    source = _workspace_mutation_path(root, payload.source_path)
    destination_directory = _workspace_mutation_path(
        root, payload.destination_directory, allow_root=True
    )
    destination = _copy_workspace_entry(source, destination_directory)
    return {
        "source_path": str(source.relative_to(root.resolve())),
        "path": str(destination.relative_to(root.resolve())),
        "kind": "directory" if destination.is_dir() else "file",
    }


@router.patch(
    "/{conversation_id}/workspace/entry",
    dependencies=[Depends(require_permissions("queries:run"))],
)
async def rename_workspace_entry(
    conversation_id: uuid.UUID,
    payload: WorkspaceRenameRequest,
    auth: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> dict[str, Any]:
    """Rename one file or folder while keeping it inside the workspace."""
    _require_workspace_write(settings, auth, conversation_id, db)
    root = _conversation_workspace(settings, auth, conversation_id, db)
    source = _workspace_mutation_path(root, payload.path)
    name = _require_valid_workspace_name(payload.new_name)
    destination = source.with_name(name)
    if destination == source:
        return {"path": str(source.relative_to(root.resolve()))}
    if destination.exists():
        raise HTTPException(status_code=409, detail="An entry with that name already exists.")

    if source.is_dir():
        try:
            destination = source.rename(destination)
        except OSError as exc:
            raise HTTPException(status_code=409, detail="The folder could not be renamed.") from exc
    elif source.is_file():
        mode = SandboxModeService(db).effective_mode(
            tenant_id=auth.tenant_id,
            user_id=auth.user_id,
            conversation_id=conversation_id,
            deployment_default=str(
                getattr(settings, "deepspace_permission_mode", "workspace-write")
            ),
        )
        from app.deepspace.services.filesystem import DeepSpaceFileSystemService

        filesystem = DeepSpaceFileSystemService(
            workspace_root=root.resolve(),
            sandbox_mode=mode,
        )
        try:
            result = await filesystem.edit(
                str(source.relative_to(root.resolve())),
                "rename",
                new_path=str(destination.relative_to(root.resolve())),
            )
        except Exception as exc:
            from app.deepspace.services.filesystem import FileSystemRefusalError

            if isinstance(exc, FileSystemRefusalError):
                raise HTTPException(status_code=409, detail=exc.message) from exc
            raise
        return {"path": result.new_path or str(destination.relative_to(root.resolve()))}
    else:
        raise HTTPException(status_code=404, detail="That workspace entry no longer exists.")
    return {"path": str(destination.relative_to(root.resolve()))}


@router.delete(
    "/{conversation_id}/workspace/entry",
    dependencies=[Depends(require_permissions("queries:run"))],
)
async def delete_workspace_entry(
    conversation_id: uuid.UUID,
    payload: WorkspaceDeleteRequest,
    auth: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> dict[str, Any]:
    """Delete one file or folder from the conversation's workspace."""
    _require_workspace_write(settings, auth, conversation_id, db)
    root = _conversation_workspace(settings, auth, conversation_id, db)
    target = _workspace_mutation_path(root, payload.path)
    mode = SandboxModeService(db).effective_mode(
        tenant_id=auth.tenant_id,
        user_id=auth.user_id,
        conversation_id=conversation_id,
        deployment_default=str(getattr(settings, "deepspace_permission_mode", "workspace-write")),
    )
    from app.deepspace.services.filesystem import DeepSpaceFileSystemService, FileSystemRefusalError

    filesystem = DeepSpaceFileSystemService(
        workspace_root=root.resolve(),
        sandbox_mode=mode,
    )
    try:
        result = await filesystem.delete(str(target.relative_to(root.resolve())), recursive=True)
    except FileSystemRefusalError as exc:
        status = 404 if exc.code == "NOT_FOUND" else 409
        raise HTTPException(status_code=status, detail=exc.message) from exc
    return result


def _resolve_workspace_file(
    settings: Settings,
    auth: AuthContext,
    conversation_id: uuid.UUID,
    db: Session,
    path: str,
) -> tuple[Path, Path]:
    """Resolve and validate one existing file inside the conversation's workspace."""
    if not path:
        raise HTTPException(status_code=400, detail="A path is required.")
    root = _conversation_workspace(settings, auth, conversation_id, db)
    target = _resolve_within(root, path)
    if not target.is_file():
        raise HTTPException(status_code=404, detail="That file does not exist in the workspace.")
    return root, target


@router.get(
    "/{conversation_id}/workspace/file",
    dependencies=[Depends(require_permissions("queries:run"))],
)
def read_workspace_file(
    conversation_id: uuid.UUID,
    path: str = Query(default=""),
    auth: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> dict[str, Any]:
    """Read one text file (and metadata) of the conversation's workspace."""
    root, target = _resolve_workspace_file(settings, auth, conversation_id, db, path)
    try:
        size_bytes = target.stat().st_size
        with target.open("rb") as handle:
            payload = handle.read(MAX_FILE_BYTES)
    except OSError as exc:
        raise HTTPException(status_code=409, detail="That file could not be read.") from exc
    mime_type = mime_type_for_path(target)
    is_text_like = mime_type.startswith("text/") or mime_type in {
        "application/javascript",
        "application/json",
        "application/xml",
        "application/toml",
        "image/svg+xml",
    }
    is_binary = b"\x00" in payload[:BINARY_PROBE_BYTES] or not is_text_like
    truncated = size_bytes > MAX_FILE_BYTES
    extracted_text = (
        _best_effort_preview_text(
            target,
            content_type=mime_type,
            size_bytes=size_bytes,
            auth=auth,
            settings=settings,
        )
        if is_binary
        else ""
    )
    archive_entries = None
    if mime_type == "application/zip" and size_bytes <= MAX_RAW_FILE_BYTES:
        try:
            archive_entries = safe_archive_entries(target.read_bytes())
        except (ApiError, OSError):
            archive_entries = None
    return {
        "path": str(target.relative_to(root.resolve())),
        "content": extracted_text if is_binary else payload.decode("utf-8", errors="replace"),
        "truncated": truncated,
        "language": _language_for(target),
        "size_bytes": size_bytes,
        "mime_type": mime_type,
        "is_binary": is_binary,
        "archive_entries": archive_entries,
    }


@router.get(
    "/{conversation_id}/workspace/file/raw",
    dependencies=[Depends(require_permissions("queries:run"))],
)
def read_workspace_file_raw(
    conversation_id: uuid.UUID,
    path: str = Query(default=""),
    download: bool = Query(default=False),
    auth: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> FileResponse:
    """Serve raw bytes of a workspace file for in-app preview or download."""
    _root, target = _resolve_workspace_file(settings, auth, conversation_id, db, path)
    try:
        size_bytes = target.stat().st_size
    except OSError as exc:
        raise HTTPException(status_code=409, detail="That file could not be read.") from exc
    if size_bytes > MAX_RAW_FILE_BYTES:
        raise HTTPException(
            status_code=413,
            detail="That file exceeds the 50 MB workspace download limit.",
        )
    return FileResponse(
        path=target,
        media_type=mime_type_for_path(target),
        filename=target.name,
        content_disposition_type="attachment" if download else "inline",
        headers={
            "X-Content-Type-Options": "nosniff",
            "Content-Security-Policy": "sandbox",
            "Cache-Control": "no-store",
        },
    )


@router.get(
    "/{conversation_id}/workspace/file/archive",
    response_model=None,
    dependencies=[Depends(require_permissions("queries:run"))],
)
def read_workspace_archive_entry(
    conversation_id: uuid.UUID,
    path: str = Query(default=""),
    entry: str = Query(default=""),
    auth: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> StreamingResponse | PlainTextResponse:
    """Read one safe ZIP entry from a workspace archive for the rich preview."""
    _root, target = _resolve_workspace_file(settings, auth, conversation_id, db, path)
    if mime_type_for_path(target) != "application/zip":
        raise HTTPException(
            status_code=422, detail="The selected workspace file is not a ZIP archive."
        )
    if not entry:
        raise HTTPException(status_code=400, detail="An archive entry is required.")
    try:
        if target.stat().st_size > MAX_RAW_FILE_BYTES:
            raise HTTPException(
                status_code=413,
                detail="That archive exceeds the 50 MB workspace preview limit.",
            )
        payload = target.read_bytes()
        entry_payload = read_archive_entry(payload, entry)
    except ApiError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc
    except OSError as exc:
        raise HTTPException(status_code=409, detail="The archive could not be read.") from exc
    content_type = mime_type_for_path(Path(entry))
    headers = {
        "X-Content-Type-Options": "nosniff",
        "Cache-Control": "no-store",
    }
    if content_type.startswith(
        ("text/", "application/json", "application/xml", "application/yaml")
    ):
        return PlainTextResponse(
            entry_payload.decode("utf-8", errors="replace"),
            media_type=content_type,
            headers=headers,
        )
    headers["Content-Length"] = str(len(entry_payload))
    return StreamingResponse(iter([entry_payload]), media_type=content_type, headers=headers)


@router.get(
    "/{conversation_id}/workspace/workflows",
    dependencies=[Depends(require_permissions("queries:run"))],
)
def list_workspace_workflows(
    conversation_id: uuid.UUID,
    auth: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> dict[str, Any]:
    """List the workflow documents one workspace holds."""
    root = _conversation_workspace(settings, auth, conversation_id, db)
    directory = _workflow_directory(root)
    workflows: list[dict[str, Any]] = []
    if directory.is_dir():
        for child in sorted(directory.iterdir(), key=lambda item: item.name.lower()):
            if child.suffix != ".json" or not child.is_file():
                continue
            document = _read_workflow_document(child)
            workflows.append(
                {
                    "name": child.stem,
                    "path": f"{WORKFLOWS_DIRECTORY}/{child.name}",
                    "valid": document is not None,
                    "step_count": len(document.get("steps") or []) if document else 0,
                    "description": str(document.get("description") or "") if document else "",
                }
            )
            if len(workflows) >= MAX_ENTRIES:
                break
    return {"workflows": workflows, "root": str(root.resolve())}


@router.get(
    "/{conversation_id}/workspace/workflows/{name}",
    dependencies=[Depends(require_permissions("queries:run"))],
)
def read_workspace_workflow(
    conversation_id: uuid.UUID,
    name: str,
    auth: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> dict[str, Any]:
    """Read one workflow document from the conversation's workspace."""
    root = _conversation_workspace(settings, auth, conversation_id, db)
    target = _workflow_document_path(root, name)
    if not target.is_file():
        raise HTTPException(
            status_code=404, detail="That workflow does not exist in the workspace."
        )
    document = _read_workflow_document(target)
    if document is None:
        raise HTTPException(status_code=422, detail="That workflow document is not valid JSON.")
    return {
        "name": name,
        "path": f"{WORKFLOWS_DIRECTORY}/{name}.json",
        "document": document,
        "content": target.read_text(encoding="utf-8", errors="replace")[
            :MAX_WORKFLOW_DOCUMENT_CHARS
        ],
    }


@router.put(
    "/{conversation_id}/workspace/workflows/{name}",
    dependencies=[Depends(require_permissions("queries:run"))],
)
def write_workspace_workflow(
    conversation_id: uuid.UUID,
    name: str,
    payload: dict[str, Any],
    auth: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> dict[str, Any]:
    """Create or replace one workflow document in the conversation's workspace."""
    root = _conversation_workspace(settings, auth, conversation_id, db)
    _require_workspace_write(settings, auth, conversation_id, db)
    target = _workflow_document_path(root, name)
    raw_document = payload.get("document")
    document = raw_document if isinstance(raw_document, dict) else payload
    try:
        steps = _workflow_steps(document)
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    rendered = json.dumps(document, ensure_ascii=False, indent=2, sort_keys=True)
    if len(rendered) > MAX_WORKFLOW_DOCUMENT_CHARS:
        raise HTTPException(
            status_code=413, detail="That workflow document is larger than the limit."
        )
    try:
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(f"{rendered}\n", encoding="utf-8")
    except OSError as exc:
        raise HTTPException(status_code=409, detail="That workflow could not be saved.") from exc
    return {
        "name": name,
        "path": f"{WORKFLOWS_DIRECTORY}/{name}.json",
        "step_count": len(steps),
    }


@router.delete(
    "/{conversation_id}/workspace/workflows/{name}",
    dependencies=[Depends(require_permissions("queries:run"))],
)
def delete_workspace_workflow(
    conversation_id: uuid.UUID,
    name: str,
    auth: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> dict[str, Any]:
    """Delete one workflow document from the conversation's workspace."""
    root = _conversation_workspace(settings, auth, conversation_id, db)
    _require_workspace_write(settings, auth, conversation_id, db)
    target = _workflow_document_path(root, name)
    if not target.is_file():
        raise HTTPException(
            status_code=404, detail="That workflow does not exist in the workspace."
        )
    try:
        target.unlink()
    except OSError as exc:
        raise HTTPException(status_code=409, detail="That workflow could not be deleted.") from exc
    return {"name": name, "deleted": True}


@router.get(
    "/{conversation_id}/workspace",
    dependencies=[Depends(require_permissions("queries:run"))],
)
def get_conversation_workspace(
    conversation_id: uuid.UUID,
    auth: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> dict[str, Any]:
    """Read the workspace the conversation works in."""
    service = WorkspaceSelectionService(db)
    recorded = service.recorded_workspace(
        tenant_id=auth.tenant_id,
        user_id=auth.user_id,
        conversation_id=conversation_id,
    )
    effective = service.effective_workspace(
        tenant_id=auth.tenant_id,
        user_id=auth.user_id,
        conversation_id=conversation_id,
    )
    try:
        workspace = find_workspace(settings, auth.tenant_id, auth.user_id, effective)
    except WorkspaceUnavailableError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    return {
        "workspace": workspace.as_dict() if workspace is not None else None,
        "recorded": recorded,
    }


@router.put(
    "/{conversation_id}/workspace",
    dependencies=[Depends(require_permissions("queries:run"))],
)
async def set_conversation_workspace(
    conversation_id: uuid.UUID,
    payload: dict[str, Any],
    auth: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> dict[str, Any]:
    """Record the workspace the conversation works in."""
    identifier = str(payload.get("workspace") or "").strip()
    try:
        workspace = find_workspace(settings, auth.tenant_id, auth.user_id, identifier)
    except WorkspaceUnavailableError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    if workspace is None:
        # A workspace that belongs to another account is not found either, so
        # a caller cannot learn that it exists.
        raise HTTPException(status_code=400, detail="No such workspace.")
    try:
        service = WorkspaceSelectionService(db)
        previous = service.effective_workspace(
            tenant_id=auth.tenant_id,
            user_id=auth.user_id,
            conversation_id=conversation_id,
        )
        result = service.set_workspace(
            tenant_id=auth.tenant_id,
            user_id=auth.user_id,
            conversation_id=conversation_id,
            workspace=workspace.id,
        )
        if previous != workspace.id:
            await terminal_manager().close_all_for_conversation(
                tenant_id=auth.tenant_id,
                user_id=auth.user_id,
                conversation_id=conversation_id,
            )
        return result
    except UnknownWorkspaceError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.get(
    "/{conversation_id}/terminals",
    dependencies=[Depends(require_permissions("queries:run"))],
)
def list_terminal_sessions(
    conversation_id: uuid.UUID,
    auth: AuthContext = Depends(get_auth_context),
    settings: Settings = Depends(get_settings),
) -> dict[str, Any]:
    """List the conversation's live terminal sessions."""
    _require_terminal_enabled(settings)
    manager = terminal_manager()
    sessions = manager.list(
        tenant_id=auth.tenant_id,
        user_id=auth.user_id,
        conversation_id=conversation_id,
    )
    return {
        "sessions": [
            {
                "session_id": session.id,
                "shell": session.shell,
                "pty": session.pty,
                "cwd": str(session.cwd),
                "created_at": session.created_at.isoformat(),
                "idle_seconds": round(session.idle_seconds(), 3),
            }
            for session in sessions
        ]
    }


@router.get(
    "/{conversation_id}/terminals/persisted",
    dependencies=[Depends(require_permissions("queries:run"))],
)
def list_persisted_terminal_sessions(
    conversation_id: uuid.UUID,
    auth: AuthContext = Depends(get_auth_context),
    settings: Settings = Depends(get_settings),
) -> dict[str, Any]:
    """List persisted daemonized PTY sessions across restarts."""
    _require_terminal_enabled(settings)
    from app.deepspace.services.pty_daemon import list_persisted_pty_sessions

    sessions = list_persisted_pty_sessions(
        tenant_id=str(auth.tenant_id),
        user_id=str(auth.user_id),
        conversation_id=str(conversation_id),
        settings=settings,
    )
    return {"sessions": sessions}


@router.post(
    "/{conversation_id}/terminals/{session_id}/restore",
    dependencies=[Depends(require_permissions("queries:run"))],
)
async def restore_persisted_terminal_session(
    conversation_id: uuid.UUID,
    session_id: str,
    auth: AuthContext = Depends(get_auth_context),
    settings: Settings = Depends(get_settings),
) -> dict[str, Any]:
    """Restore a persisted PTY session with its recorded scrollback."""
    _require_terminal_enabled(settings)
    manager = terminal_manager()
    try:
        session, scrollback = await manager.restore_persisted(
            session_id,
            tenant_id=auth.tenant_id,
            user_id=auth.user_id,
            conversation_id=conversation_id,
            settings=settings,
        )
    except TerminalNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    return {
        "session": {
            "session_id": session.id,
            "shell": session.shell,
            "pty": session.pty,
            "cwd": str(session.cwd),
            "created_at": session.created_at.isoformat(),
            "idle_seconds": round(session.idle_seconds(), 3),
        },
        "scrollback": scrollback,
    }


@router.get(
    "/{conversation_id}/terminals/shells",
    dependencies=[Depends(require_permissions("queries:run"))],
)
async def list_terminal_shells(
    conversation_id: uuid.UUID,
    request: Request,
    auth: AuthContext = Depends(get_auth_context),
    settings: Settings = Depends(get_settings),
) -> dict[str, Any]:
    """List the shells this host can actually start for this caller."""
    del conversation_id
    _require_terminal_enabled(settings)
    shells = available_shells()
    try:
        selected = default_shell()
    except ShellUnavailableError:
        selected = None
    store = getattr(request.app.state, "deepspace_terminal_preferences", None)
    if store is not None:
        preferences = await store.get(auth)
        if preferences.default_shell in shells:
            selected = preferences.default_shell
    return {"shells": list(shells), "default_shell": selected}


@router.post(
    "/{conversation_id}/terminals",
    dependencies=[Depends(require_permissions("queries:run"))],
)
async def open_terminal_session(
    conversation_id: uuid.UUID,
    payload: dict[str, Any],
    request: Request,
    auth: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> dict[str, Any]:
    """Open a persistent terminal session for the conversation."""
    _require_terminal_enabled(settings)
    from app.deepspace.services.terminal_preferences import TerminalPreferences

    preferences_store = getattr(request.app.state, "deepspace_terminal_preferences", None)
    preferences = (
        await preferences_store.get(auth)
        if preferences_store is not None
        else TerminalPreferences()
    )
    requested_shell = str(payload.get("shell") or "").strip()
    if not requested_shell and preferences.default_shell in available_shells():
        requested_shell = str(preferences.default_shell)
    try:
        shell = requested_shell or default_shell()
    except ShellUnavailableError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    if shell not in {"bash", "pwsh", "cmd"}:
        raise HTTPException(status_code=400, detail="That shell is not available.")
    rows = payload.get("rows", preferences.rows)
    columns = payload.get("columns", preferences.columns)
    if (
        isinstance(rows, bool)
        or not isinstance(rows, int)
        or not 1 <= rows <= 500
        or isinstance(columns, bool)
        or not isinstance(columns, int)
        or not 1 <= columns <= 500
    ):
        raise HTTPException(
            status_code=422,
            detail="Terminal rows and columns must be integers between 1 and 500.",
        )
    manager = terminal_manager()
    try:
        session = await manager.open(
            tenant_id=auth.tenant_id,
            user_id=auth.user_id,
            conversation_id=conversation_id,
            settings=settings,
            shell=shell,  # type: ignore[arg-type]  # nosec B604 -- validated ShellKind; child processes use argv without shell=True.
            cwd=str(payload.get("cwd") or "") or None,
            command=str(payload.get("command") or "") or None,
            workspace_root=_conversation_workspace(settings, auth, conversation_id, db),
            rows=rows,
            columns=columns,
        )
    except ShellUnavailableError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except SandboxUnavailableError as exc:
        raise ApiError(
            code="SANDBOX_UNAVAILABLE",
            message=str(exc),
            status_code=503,
            details={"runner_options": list(exc.options)},
        ) from exc
    except TerminalLimitError as exc:
        raise HTTPException(status_code=429, detail=str(exc)) from exc
    except TerminalError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    return {
        "session_id": session.id,
        "shell": session.shell,
        "pty": session.pty,
        "cwd": str(session.cwd),
        "output": session.process.peek(16384),
    }


@router.websocket("/{conversation_id}/terminals/{session_id}/stream")
async def terminal_stream(
    websocket: WebSocket,
    conversation_id: uuid.UUID,
    session_id: str,
) -> None:
    """Stream one owned PTY and accept interactive terminal input.

    The browser cannot attach an Authorization header during a WebSocket
    handshake, so this endpoint accepts the same short-lived access token and
    tenant id in query parameters as the other authenticated application
    sockets.  The terminal session itself remains scoped by the authenticated
    tenant, user, and conversation.
    """
    db = SessionLocal()
    manager = terminal_manager()
    session = None
    queue: asyncio.Queue[bytes | None] | None = None
    receive_task: asyncio.Task[str] | None = None
    output_task: asyncio.Task[bytes | None] | None = None
    try:
        settings = get_settings()
        try:
            auth = await _authenticate_websocket_auth_context(websocket, db=db, settings=settings)
            _require_websocket_permissions(auth)
        except ApiError:
            await websocket.close(code=1008, reason="Authentication required")
            return

        try:
            _require_terminal_enabled(settings)
        except ApiError as exc:
            await websocket.close(code=1013, reason=exc.message)
            return

        try:
            session, initial_output, queue = manager.subscribe(
                session_id,
                tenant_id=auth.tenant_id,
                user_id=auth.user_id,
                conversation_id=conversation_id,
            )
        except TerminalNotFoundError:
            await websocket.close(code=4404, reason="Terminal session not found")
            return

        await websocket.accept()
        if initial_output:
            await websocket.send_json({"type": "output", "data": initial_output})
        await websocket.send_json(
            {
                "type": "ready",
                "shell": session.shell,
                "pty": session.pty,
                "cwd": str(session.cwd),
                "alive": session.process.is_alive,
            }
        )

        receive_task = asyncio.create_task(websocket.receive_text())
        output_task = asyncio.create_task(queue.get())
        while True:
            done, _ = await asyncio.wait(
                (receive_task, output_task),
                return_when=asyncio.FIRST_COMPLETED,
            )
            if output_task in done:
                chunk = output_task.result()
                if chunk is None:
                    await websocket.send_json({"type": "exit", "alive": False})
                    break
                await websocket.send_bytes(chunk)
                output_task = asyncio.create_task(queue.get())

            if receive_task in done:
                try:
                    message = json.loads(receive_task.result())
                except WebSocketDisconnect:
                    break
                except (TypeError, ValueError):
                    await websocket.send_json(
                        {"type": "error", "message": "Terminal messages must be JSON."}
                    )
                    receive_task = asyncio.create_task(websocket.receive_text())
                    continue

                if isinstance(message, dict):
                    message_type = message.get("type")
                    try:
                        if message_type == "input" and isinstance(message.get("data"), str):
                            await manager.write(
                                session_id,
                                tenant_id=auth.tenant_id,
                                user_id=auth.user_id,
                                conversation_id=conversation_id,
                                data=message["data"],
                            )
                        elif message_type == "resize":
                            columns = message.get("columns")
                            rows = message.get("rows")
                            if not isinstance(columns, int) or not isinstance(rows, int):
                                raise TerminalError("Terminal dimensions must be integers.")
                            await manager.resize(
                                session_id,
                                tenant_id=auth.tenant_id,
                                user_id=auth.user_id,
                                conversation_id=conversation_id,
                                columns=columns,
                                rows=rows,
                            )
                        elif message_type == "signal":
                            sig = signal_number(str(message.get("signal") or ""))
                            if sig is None:
                                raise TerminalError("That terminal signal is not supported.")
                            await manager.signal(
                                session_id,
                                tenant_id=auth.tenant_id,
                                user_id=auth.user_id,
                                conversation_id=conversation_id,
                                sig=sig,
                            )
                        elif message_type == "ping":
                            await websocket.send_json({"type": "pong"})
                    except TerminalNotFoundError:
                        await websocket.send_json(
                            {"type": "exit", "alive": False, "message": "Terminal session closed."}
                        )
                        break
                    except TerminalError as exc:
                        await websocket.send_json({"type": "error", "message": str(exc)})
                receive_task = asyncio.create_task(websocket.receive_text())
    except WebSocketDisconnect:
        return
    except Exception:  # noqa: BLE001 - a socket failure must not kill the API process.
        logger.exception("DeepSpace terminal WebSocket failed")
        try:
            await websocket.close(code=1011, reason="Terminal stream failed")
        except Exception:  # noqa: BLE001 - cleanup must not mask the socket failure.
            logger.debug("Terminal WebSocket close failed", exc_info=True)
    finally:
        for task in (receive_task, output_task):
            if task is not None and not task.done():
                task.cancel()
        for task in (receive_task, output_task):
            if task is not None:
                with contextlib.suppress(asyncio.CancelledError, WebSocketDisconnect):
                    await task
        if session is not None and queue is not None:
            manager.unsubscribe(session, queue)
        db.close()


@router.get(
    "/{conversation_id}/terminals/{session_id}",
    dependencies=[Depends(require_permissions("queries:run"))],
)
async def read_terminal_session(
    conversation_id: uuid.UUID,
    session_id: str,
    max_bytes: int = Query(default=16384, ge=1, le=262_144),
    auth: AuthContext = Depends(get_auth_context),
    settings: Settings = Depends(get_settings),
) -> dict[str, Any]:
    """Read the buffered output of one terminal session."""
    _require_terminal_enabled(settings)
    manager = terminal_manager()
    try:
        result = await manager.read(
            session_id,
            tenant_id=auth.tenant_id,
            user_id=auth.user_id,
            conversation_id=conversation_id,
            max_bytes=max_bytes,
        )
    except TerminalNotFoundError as exc:
        raise HTTPException(status_code=404, detail="No such terminal session.") from exc
    except TerminalError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    return {
        "output": result.output,
        "truncated": result.truncated,
        "dropped_bytes": result.dropped_bytes,
        "alive": result.alive,
    }


@router.post(
    "/{conversation_id}/terminals/{session_id}",
    dependencies=[Depends(require_permissions("queries:run"))],
)
async def write_terminal_session(
    conversation_id: uuid.UUID,
    session_id: str,
    payload: dict[str, Any],
    auth: AuthContext = Depends(get_auth_context),
    settings: Settings = Depends(get_settings),
) -> dict[str, Any]:
    """Send input to one terminal session."""
    _require_terminal_enabled(settings)
    data = str(payload.get("data") or "")
    if not data:
        raise HTTPException(status_code=400, detail="There is nothing to send.")
    manager = terminal_manager()
    try:
        written = await manager.write(
            session_id,
            tenant_id=auth.tenant_id,
            user_id=auth.user_id,
            conversation_id=conversation_id,
            data=data,
        )
        # The reason tells the caller whether the session finished, is waiting
        # for input, or went quiet.
        wait_reason = await manager.wait_for_reason(
            session_id,
            tenant_id=auth.tenant_id,
            user_id=auth.user_id,
            conversation_id=conversation_id,
        )
    except TerminalNotFoundError as exc:
        raise HTTPException(status_code=404, detail="No such terminal session.") from exc
    except TerminalError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    return {"written_bytes": written, "wait_reason": wait_reason}


@router.delete(
    "/{conversation_id}/terminals/{session_id}",
    dependencies=[Depends(require_permissions("queries:run"))],
)
async def close_terminal_session(
    conversation_id: uuid.UUID,
    session_id: str,
    auth: AuthContext = Depends(get_auth_context),
) -> dict[str, Any]:
    """Close one terminal session."""
    manager = terminal_manager()
    try:
        closed = await manager.close(
            session_id,
            tenant_id=auth.tenant_id,
            user_id=auth.user_id,
            conversation_id=conversation_id,
        )
    except TerminalNotFoundError as exc:
        raise HTTPException(status_code=404, detail="No such terminal session.") from exc
    except TerminalError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    return {"closed": closed}


@router.get(
    "/settings/forms",
    dependencies=[Depends(require_permissions("queries:run"))],
)
def describe_settings_forms(
    namespace: SettingsNamespace | None = Query(default=None),
    redact_secrets: bool = Query(default=True),
    auth: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> dict[str, Any]:
    """Describe settings forms for UI generation — DSH describe() parity."""
    service = SettingsFormsService(db)
    return service.describe(
        namespace=namespace,
        redact_secrets=redact_secrets,
    )


@router.put(
    "/settings/forms/{namespace}",
    dependencies=[Depends(require_permissions("queries:run"))],
)
def update_settings_form(
    namespace: SettingsNamespace,
    payload: dict[str, Any],
    expected_revision: int | None = Query(default=None),
    auth: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> dict[str, Any]:
    """Merge patch into settings — DSH update() parity."""
    service = SettingsFormsService(db)
    return service.update(
        namespace=namespace.value,
        patch=payload,
        expected_revision=expected_revision,
    )


@router.post(
    "/settings/forms/{namespace}/replace",
    dependencies=[Depends(require_permissions("queries:run"))],
)
def replace_settings_form(
    namespace: SettingsNamespace,
    payload: dict[str, Any],
    expected_revision: int | None = Query(default=None),
    auth: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> dict[str, Any]:
    """Replace entire settings section — DSH replace() parity."""
    service = SettingsFormsService(db)
    return service.replace(
        namespace=namespace.value,
        section=payload,
        expected_revision=expected_revision,
    )


@router.post(
    "/settings/forms/{namespace}/mutate",
    dependencies=[Depends(require_permissions("queries:run"))],
)
def mutate_settings_form(
    namespace: SettingsNamespace,
    payload: dict[str, Any],
    expected_revision: int | None = Query(default=None),
    auth: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> dict[str, Any]:
    """Apply path operations — DSH mutate() parity."""
    service = SettingsFormsService(db)
    return service.mutate(
        namespace=namespace.value,
        ops=payload.get("ops", []),
        expected_revision=expected_revision,
    )


@router.post(
    "/settings/forms/import",
    dependencies=[Depends(require_permissions("queries:run"))],
)
def import_legacy_settings(
    payload: dict[str, Any],
    auth: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> dict[str, Any]:
    """Import legacy settings.yaml — DSH importLegacyDocument() parity."""
    service = SettingsFormsService(db)
    legacy_path = payload.get("legacy_path", "")
    return service.import_legacy(legacy_path)


@router.get(
    "/settings/forms/{namespace}/ui-schema",
    dependencies=[Depends(require_permissions("queries:run"))],
)
def get_ui_schema(
    namespace: SettingsNamespace,
    auth: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> dict[str, Any]:
    """Get UI schema for react-jsonschema-form."""
    from app.deepspace.services.settings_forms import FormGenerator

    service = SettingsFormsService(db)
    form = service.form
    if form.namespace != namespace:
        raise HTTPException(status_code=404, detail="Namespace not found")
    return {
        "json_schema": FormGenerator.to_react_json_schema(form),
        "ui_schema": FormGenerator.to_ui_schema(form),
    }


__all__ = ["router"]
