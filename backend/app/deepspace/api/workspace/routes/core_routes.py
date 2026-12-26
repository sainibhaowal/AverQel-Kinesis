from __future__ import annotations

from fastapi import Depends, Query

from .shared import (
    DEFAULT_WORKSPACE_ID,
    MAX_FILE_BYTES,
    MAX_RAW_FILE_BYTES,
    SKIPPED_DIRECTORIES,
    Any,
    ApiError,
    AuthContext,
    DuplicateWorkspaceError,
    ExtractorRouter,
    HTTPException,
    InvalidWorkspaceNameError,
    Path,
    PurePosixPath,
    PureWindowsPath,
    Request,
    SandboxModeService,
    Session,
    Settings,
    TerminalPreferencesRequest,
    UnknownWorkspaceError,
    WorkspaceCopyRequest,
    WorkspaceRenameRequest,
    WorkspaceSelectionService,
    WorkspaceUnavailableError,
    _terminal_preferences_store,
    activities_as_dict,
    activity_summary,
    available_shells,
    close_workspace_terminals,
    conversations_in_workspace,
    create_workspace,
    delete_workspace,
    find_workspace,
    get_auth_context,
    get_db,
    get_settings,
    json,
    list_workspaces,
    move_workspace,
    os,
    re,
    rename_workspace,
    require_permissions,
    router,
    shutil,
    uuid,
    workspace_activities,
    workspace_projects,
    workspace_root_for,
)  # noqa: F401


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
    from app.deepspace.services.workspace.core.workspace_registry_db import get_registry_service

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
    from app.deepspace.services.workspace.core.workspace_registry_db import get_registry_service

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
        from app.deepspace.services.workspace.files.filesystem import DeepSpaceFileSystemService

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
            from app.deepspace.services.workspace.files.filesystem import FileSystemRefusalError

            if isinstance(exc, FileSystemRefusalError):
                raise HTTPException(status_code=409, detail=exc.message) from exc
            raise
        return {"path": result.new_path or str(destination.relative_to(root.resolve()))}
    else:
        raise HTTPException(status_code=404, detail="That workspace entry no longer exists.")
    return {"path": str(destination.relative_to(root.resolve()))}
