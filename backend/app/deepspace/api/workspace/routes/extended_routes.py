from __future__ import annotations

from fastapi import Depends, Query

from .core_routes import (
    MAX_ENTRIES,
    MAX_WORKFLOW_DOCUMENT_CHARS,
    _best_effort_preview_text,
    _language_for,
    _read_workflow_document,
    _require_terminal_enabled,
    _resolve_within,
    _workflow_directory,
    _workflow_document_path,
    _workspace_mutation_path,
)
from .shared import (
    BINARY_PROBE_BYTES,
    MAX_FILE_BYTES,
    WORKFLOWS_DIRECTORY,
    Any,
    ApiError,
    AuthContext,
    FileResponse,
    HTTPException,
    Path,
    PlainTextResponse,
    Request,
    SandboxModeService,
    SandboxUnavailableError,
    Session,
    SessionLocal,
    Settings,
    SettingsFormsService,
    SettingsNamespace,
    ShellUnavailableError,
    StreamingResponse,
    TerminalError,
    TerminalLimitError,
    TerminalNotFoundError,
    UnknownWorkspaceError,
    WebSocket,
    WebSocketDisconnect,
    WorkspaceDeleteRequest,
    WorkspaceSelectionService,
    WorkspaceUnavailableError,
    _authenticate_websocket_auth_context,
    _require_websocket_permissions,
    _workflow_steps,
    asyncio,
    available_shells,
    contextlib,
    default_shell,
    find_workspace,
    get_auth_context,
    get_db,
    get_settings,
    json,
    logger,
    mime_type_for_path,
    read_archive_entry,
    require_permissions,
    router,
    safe_archive_entries,
    signal_number,
    terminal_manager,
    uuid,
)  # noqa: F401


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
    _ws_facade()._require_workspace_write(settings, auth, conversation_id, db)
    root = _ws_facade()._conversation_workspace(settings, auth, conversation_id, db)
    target = _workspace_mutation_path(root, payload.path)
    mode = SandboxModeService(db).effective_mode(
        tenant_id=auth.tenant_id,
        user_id=auth.user_id,
        conversation_id=conversation_id,
        deployment_default=str(getattr(settings, "deepspace_permission_mode", "workspace-write")),
    )
    from app.deepspace.services.workspace.files.filesystem import (
        DeepSpaceFileSystemService,
        FileSystemRefusalError,
    )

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
    from app.deepspace.api.workspace import routes as _ws

    root = _ws._conversation_workspace(settings, auth, conversation_id, db)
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
    from app.deepspace.api.workspace import routes as _ws

    if mime_type == "application/zip" and size_bytes <= _ws.MAX_RAW_FILE_BYTES:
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
    from app.deepspace.api.workspace import routes as _ws

    if size_bytes > _ws.MAX_RAW_FILE_BYTES:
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
        from app.deepspace.api.workspace import routes as _ws

        if target.stat().st_size > _ws.MAX_RAW_FILE_BYTES:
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
    root = _ws_facade()._conversation_workspace(settings, auth, conversation_id, db)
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
    root = _ws_facade()._conversation_workspace(settings, auth, conversation_id, db)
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
    root = _ws_facade()._conversation_workspace(settings, auth, conversation_id, db)
    _ws_facade()._require_workspace_write(settings, auth, conversation_id, db)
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
    root = _ws_facade()._conversation_workspace(settings, auth, conversation_id, db)
    _ws_facade()._require_workspace_write(settings, auth, conversation_id, db)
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
    from app.deepspace.services.remote.pty_daemon import list_persisted_pty_sessions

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
    from app.deepspace.api.workspace import routes as _ws
    from app.deepspace.services.remote.terminal_preferences import TerminalPreferences

    preferences_store = getattr(request.app.state, "deepspace_terminal_preferences", None)
    preferences = (
        await preferences_store.get(auth)
        if preferences_store is not None
        else TerminalPreferences()
    )
    requested_shell = str(payload.get("shell") or "").strip()
    if not requested_shell and preferences.default_shell in _ws.available_shells():
        requested_shell = str(preferences.default_shell)
    try:
        shell = requested_shell or _ws.default_shell()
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
    manager = _ws.terminal_manager()
    try:
        session = await manager.open(
            tenant_id=auth.tenant_id,
            user_id=auth.user_id,
            conversation_id=conversation_id,
            settings=settings,
            shell=shell,  # type: ignore[arg-type]  # nosec B604 -- validated ShellKind; child processes use argv without shell=True.
            cwd=str(payload.get("cwd") or "") or None,
            command=str(payload.get("command") or "") or None,
            workspace_root=_ws._conversation_workspace(settings, auth, conversation_id, db),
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
    from app.deepspace.services.plugins.settings_forms import FormGenerator

    service = SettingsFormsService(db)
    form = service.form
    if form.namespace != namespace:
        raise HTTPException(status_code=404, detail="Namespace not found")
    return {
        "json_schema": FormGenerator.to_react_json_schema(form),
        "ui_schema": FormGenerator.to_ui_schema(form),
    }


def _ws_facade() -> Any:
    from app.deepspace.api.workspace import routes as _m

    return _m
