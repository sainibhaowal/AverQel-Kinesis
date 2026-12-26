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
from app.deepspace.api.sessions.chats import (
    _authenticate_websocket_auth_context,
    _require_websocket_permissions,
)
from app.deepspace.services.plugins.settings_forms import (
    SettingsFormsService,
    SettingsNamespace,
)
from app.deepspace.services.remote.terminals import (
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
from app.deepspace.services.sandbox.sandbox_mode import SandboxModeService
from app.deepspace.services.tools.execution.workflow import WORKFLOWS_DIRECTORY, _workflow_steps
from app.deepspace.services.workspace.artifacts.library_storage import (
    read_archive_entry,
    safe_archive_entries,
)
from app.deepspace.services.workspace.core.workspace_activity import (
    activities_as_dict,
    activity_summary,
    close_workspace_terminals,
    workspace_activities,
)
from app.deepspace.services.workspace.core.workspace_root import (
    DEFAULT_WORKSPACE_ID,
    WorkspaceUnavailableError,
    workspace_root_for,
)
from app.deepspace.services.workspace.core.workspace_snapshot import (
    BINARY_PROBE_BYTES,
    mime_type_for_path,
)
from app.deepspace.services.workspace.core.workspaces import (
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


router = APIRouter(prefix="/deepspace/chats", tags=["deepspace-workspace"])

__all__ = [
    "APIRouter",
    "Any",
    "ApiError",
    "AuthContext",
    "BINARY_PROBE_BYTES",
    "BaseModel",
    "DEFAULT_WORKSPACE_ID",
    "Depends",
    "DuplicateWorkspaceError",
    "ExtractorRouter",
    "Field",
    "FileResponse",
    "HTTPException",
    "InvalidWorkspaceNameError",
    "MAX_FILE_BYTES",
    "MAX_RAW_FILE_BYTES",
    "Path",
    "PlainTextResponse",
    "PurePosixPath",
    "PureWindowsPath",
    "Query",
    "Request",
    "SKIPPED_DIRECTORIES",
    "SandboxModeService",
    "SandboxUnavailableError",
    "Session",
    "SessionLocal",
    "Settings",
    "SettingsFormsService",
    "SettingsNamespace",
    "ShellUnavailableError",
    "StreamingResponse",
    "TerminalError",
    "TerminalLimitError",
    "TerminalNotFoundError",
    "TerminalPreferencesRequest",
    "UnknownWorkspaceError",
    "WORKFLOWS_DIRECTORY",
    "WebSocket",
    "WebSocketDisconnect",
    "WorkspaceCopyRequest",
    "WorkspaceDeleteRequest",
    "WorkspaceRenameRequest",
    "WorkspaceSelectionService",
    "WorkspaceUnavailableError",
    "_authenticate_websocket_auth_context",
    "_require_websocket_permissions",
    "_terminal_preferences_store",
    "_workflow_steps",
    "activities_as_dict",
    "activity_summary",
    "asyncio",
    "available_shells",
    "close_workspace_terminals",
    "contextlib",
    "conversations_in_workspace",
    "create_workspace",
    "default_shell",
    "delete_workspace",
    "find_workspace",
    "get_auth_context",
    "get_db",
    "get_settings",
    "json",
    "list_workspaces",
    "logger",
    "logging",
    "mime_type_for_path",
    "move_workspace",
    "os",
    "re",
    "read_archive_entry",
    "rename_workspace",
    "require_permissions",
    "router",
    "safe_archive_entries",
    "shutil",
    "signal_number",
    "terminal_manager",
    "uuid",
    "workspace_activities",
    "workspace_projects",
    "workspace_root_for",
]
