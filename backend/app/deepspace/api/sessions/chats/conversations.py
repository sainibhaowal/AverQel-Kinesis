from __future__ import annotations

from fastapi import Depends, Query

from .shared import (
    CONVERSATION_KIND,
    Annotated,
    Any,
    ApiError,
    AuthContext,
    BulkDeleteRequest,
    ChatHistoryResponse,
    ConversationAppendContentRequest,
    ConversationCreateRequest,
    ConversationForkRequest,
    ConversationHandoffRequest,
    ConversationListResponse,
    ConversationRetentionProtectionRequest,
    ConversationRetentionSchema,
    ConversationRevertRequest,
    ConversationSchema,
    ConversationUpdate,
    DeepSpaceChatRepository,
    DeepSpaceContextCache,
    DeepSpaceRequestMetricsRepository,
    DeepSpaceRuntimeStore,
    DeepSpaceTurnQueueStore,
    HTTPException,
    MessageSchema,
    Path,
    Response,
    Session,
    Settings,
    StorageArchiveManifest,
    StorageLifecycleService,
    StorageService,
    _conversation_retention_item,
    _conversation_retention_response,
    _publish_conversation_event,
    _resolve_chat_workspace_root,
    _safe_history_metadata,
    _serialize_message,
    _visible_conversation_schemas,
    get_auth_context,
    get_conversation_fork_service,
    get_db,
    get_settings,
    is_admin_role,
    load_events,
    logger,
    require_permissions,
    router,
    select,
    timeline_events,
    uuid,
)  # noqa: F401


@router.get(
    "/operational-summary",
    response_model=dict[str, Any],
    dependencies=[Depends(require_permissions("queries:run"))],
)
async def operational_summary(
    auth: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """Tenant/user-scoped, redacted provider latency and failure summary."""
    return DeepSpaceRequestMetricsRepository(db).summary(
        tenant_id=auth.tenant_id, user_id=auth.user_id
    )


@router.get(
    "",
    response_model=ConversationListResponse,
    dependencies=[Depends(require_permissions("queries:run"))],
)
async def list_conversations(
    auth: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
    include_archived: bool = False,
) -> ConversationListResponse:
    from app.deepspace.integrations.client_proxy import client_proxy_registry

    if client_proxy_registry.is_storage_connected(str(auth.tenant_id), str(auth.user_id)):
        data = await client_proxy_registry.db_proxy_call(
            str(auth.tenant_id),
            str(auth.user_id),
            "db.chats.list_conversations",
            {
                "limit": limit,
                "offset": offset,
                "user_id": str(auth.user_id),
                "kind": CONVERSATION_KIND,
                "include_archived": include_archived,
            },
            channel="storage",
        )
        visible_items = _visible_conversation_schemas(data)
        return ConversationListResponse(items=visible_items, total=len(visible_items))

    repo = DeepSpaceChatRepository(db)
    items = repo.list_conversations(
        tenant_id=auth.tenant_id,
        user_id=auth.user_id,
        kind=CONVERSATION_KIND,
        limit=limit,
        offset=offset,
        include_archived=include_archived,
    )
    visible_items = _visible_conversation_schemas(items)
    return ConversationListResponse(items=visible_items, total=len(visible_items))


@router.get(
    "/archived",
    response_model=ConversationListResponse,
    dependencies=[Depends(require_permissions("queries:run"))],
)
async def list_archived_conversations(
    auth: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
    limit: Annotated[int, Query(ge=1, le=100)] = 50,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> ConversationListResponse:
    """List archived DeepSpace conversations without exposing other sources."""
    repo = DeepSpaceChatRepository(db)
    items = repo.list_archived_conversations(
        tenant_id=auth.tenant_id,
        user_id=auth.user_id,
        kind=CONVERSATION_KIND,
        limit=limit,
        offset=offset,
    )
    return ConversationListResponse(
        items=[ConversationSchema.model_validate(item) for item in items],
        total=len(items),
    )


@router.get(
    "/retention/{conversation_id}",
    response_model=ConversationRetentionSchema,
    dependencies=[Depends(require_permissions("queries:run"))],
)
async def get_conversation_retention(
    conversation_id: uuid.UUID,
    auth: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
) -> ConversationRetentionSchema:
    repo = DeepSpaceChatRepository(db)
    if (
        repo.get_conversation(
            tenant_id=auth.tenant_id,
            conversation_id=conversation_id,
            user_id=auth.user_id,
            kind=CONVERSATION_KIND,
        )
        is None
    ):
        raise ApiError(
            code="NOT_FOUND", message="DeepSpace conversation not found.", status_code=404
        )
    item = _conversation_retention_item(
        db, tenant_id=auth.tenant_id, conversation_id=conversation_id
    )
    if item is None:
        raise ApiError(
            code="NOT_FOUND", message="Retention state is not available.", status_code=404
        )
    manifest = db.execute(
        select(StorageArchiveManifest).where(
            StorageArchiveManifest.tenant_id == auth.tenant_id,
            StorageArchiveManifest.lifecycle_item_id == item.id,
        )
    ).scalar_one_or_none()
    return _conversation_retention_response(
        item, restored_at=manifest.restored_at if manifest else None
    )


@router.post(
    "/{conversation_id}/restore",
    response_model=ConversationRetentionSchema,
    dependencies=[Depends(require_permissions("queries:run"))],
)
async def restore_conversation(
    conversation_id: uuid.UUID,
    auth: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
) -> ConversationRetentionSchema:
    repo = DeepSpaceChatRepository(db)
    if (
        repo.get_conversation(
            tenant_id=auth.tenant_id,
            conversation_id=conversation_id,
            user_id=auth.user_id,
            kind=CONVERSATION_KIND,
        )
        is None
    ):
        raise ApiError(
            code="NOT_FOUND", message="DeepSpace conversation not found.", status_code=404
        )
    item = _conversation_retention_item(
        db, tenant_id=auth.tenant_id, conversation_id=conversation_id
    )
    if item is None:
        raise ApiError(
            code="NOT_FOUND", message="Archived conversation was not found.", status_code=404
        )
    try:
        manifest = StorageLifecycleService(db).restore_item(
            tenant_id=auth.tenant_id,
            item_id=item.id,
            user_id=auth.user_id,
            is_admin=is_admin_role(auth.roles),
        )
        db.commit()
        return _conversation_retention_response(item, restored_at=manifest.restored_at)
    except ValueError as exc:
        db.rollback()
        raise ApiError(code="INVALID_REQUEST", message=str(exc), status_code=422) from exc


@router.patch(
    "/{conversation_id}/retention/protection",
    response_model=ConversationRetentionSchema,
    dependencies=[Depends(require_permissions("queries:run"))],
)
async def update_conversation_retention_protection(
    conversation_id: uuid.UUID,
    payload: ConversationRetentionProtectionRequest,
    auth: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
) -> ConversationRetentionSchema:
    repo = DeepSpaceChatRepository(db)
    if (
        repo.get_conversation(
            tenant_id=auth.tenant_id,
            conversation_id=conversation_id,
            user_id=auth.user_id,
            kind=CONVERSATION_KIND,
        )
        is None
    ):
        raise ApiError(
            code="NOT_FOUND", message="DeepSpace conversation not found.", status_code=404
        )
    if (payload.legal_hold is not None or payload.admin_exempt is not None) and not is_admin_role(
        auth.roles
    ):
        raise ApiError(
            code="FORBIDDEN",
            message="Only tenant admins can change legal holds or exemptions.",
            status_code=403,
        )
    item = _conversation_retention_item(
        db, tenant_id=auth.tenant_id, conversation_id=conversation_id
    )
    if item is None:
        raise ApiError(
            code="NOT_FOUND", message="Retention state is not available.", status_code=404
        )
    try:
        item = StorageLifecycleService(db).set_source_protection(
            tenant_id=auth.tenant_id,
            category="chat_history",
            source_type="conversation",
            source_id=str(conversation_id),
            pinned=payload.pinned,
            legal_hold=payload.legal_hold,
            admin_exempt=payload.admin_exempt,
            reason=payload.reason,
        )
        db.commit()
        return _conversation_retention_response(item)
    except ValueError as exc:
        db.rollback()
        raise ApiError(code="INVALID_REQUEST", message=str(exc), status_code=422) from exc


@router.post(
    "",
    response_model=ConversationSchema,
    dependencies=[Depends(require_permissions("queries:run"))],
)
async def create_conversation(
    payload: ConversationCreateRequest | None = None,
    auth: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
) -> ConversationSchema:
    from app.deepspace.integrations.client_proxy import client_proxy_registry

    data = payload or ConversationCreateRequest()
    if client_proxy_registry.is_storage_connected(str(auth.tenant_id), str(auth.user_id)):
        conversation = await client_proxy_registry.db_proxy_call(
            str(auth.tenant_id),
            str(auth.user_id),
            "db.chats.create_conversation",
            {
                "user_id": str(auth.user_id),
                "title": data.title,
                "content_html": data.content_html,
                "kind": CONVERSATION_KIND,
            },
            channel="storage",
        )
        repo = DeepSpaceChatRepository(db)
        conversation_id = uuid.UUID(str(conversation["id"]))
        if (
            repo.get_conversation(
                tenant_id=auth.tenant_id,
                conversation_id=conversation_id,
                user_id=auth.user_id,
                kind=CONVERSATION_KIND,
            )
            is None
        ):
            repo.create_conversation(
                tenant_id=auth.tenant_id,
                user_id=auth.user_id,
                conversation_id=conversation_id,
                kind=CONVERSATION_KIND,
                title=str(conversation.get("title") or data.title),
            )
            db.commit()
        result = ConversationSchema.model_validate(conversation)
        await _publish_conversation_event(
            auth=auth, event_type="conversation.created", conversation_id=conversation_id
        )
        return result

    repo = DeepSpaceChatRepository(db)
    conversation = repo.create_conversation(
        tenant_id=auth.tenant_id,
        user_id=auth.user_id,
        kind=CONVERSATION_KIND,
        title=data.title,
        content_html=data.content_html,
    )
    db.commit()
    result = ConversationSchema.model_validate(conversation)
    await _publish_conversation_event(
        auth=auth, event_type="conversation.created", conversation_id=conversation.id
    )
    return result


@router.post(
    "/{conversation_id}/fork",
    response_model=ConversationSchema,
    dependencies=[Depends(require_permissions("queries:run"))],
)
async def fork_conversation(
    conversation_id: uuid.UUID,
    payload: ConversationForkRequest,
    auth: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> ConversationSchema:
    """Fork a conversation, optionally copying files and history."""
    try:
        result = await get_conversation_fork_service(settings).fork(
            db,
            auth=auth,
            conversation_id=conversation_id,
            turn=payload.turn,
            message_id=payload.message_id,
            title=payload.title,
            copy_files=payload.copy_files,
        )
    except ValueError as exc:
        status_code = 404 if "not found" in str(exc).lower() else 422
        raise HTTPException(status_code=status_code, detail=str(exc)) from exc
    new_conversation = DeepSpaceChatRepository(db).get_conversation(
        tenant_id=auth.tenant_id,
        user_id=auth.user_id,
        conversation_id=result.conversation_id,
    )
    if new_conversation is None:
        raise HTTPException(status_code=500, detail="Fork was created but could not be reloaded")
    result = ConversationSchema.model_validate(new_conversation)
    await _publish_conversation_event(
        auth=auth, event_type="conversation.forked", conversation_id=new_conversation.id
    )
    return result


@router.get(
    "/{conversation_id}/snapshots",
    dependencies=[Depends(require_permissions("queries:run"))],
)
async def list_turn_snapshots(
    conversation_id: uuid.UUID,
    auth: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> dict[str, Any]:
    """List durable turn-by-turn workspace snapshots for a conversation."""
    from app.deepspace.services.context.conversation.turn_snapshots import TurnSnapshotService

    _resolve_chat_workspace_root(db, auth, settings, conversation_id)
    return TurnSnapshotService().list_snapshots(
        tenant_id=auth.tenant_id,
        conversation_id=conversation_id,
    )


@router.get(
    "/{conversation_id}/revert/preview",
    dependencies=[Depends(require_permissions("queries:run"))],
)
async def preview_message_revert(
    conversation_id: uuid.UUID,
    message_id: uuid.UUID = Query(...),
    auth: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> dict[str, Any]:
    """Preview workspace file diffs for reverting to a specific message snapshot."""
    from app.deepspace.services.context.conversation.turn_snapshots import TurnSnapshotService

    root = _resolve_chat_workspace_root(db, auth, settings, conversation_id)
    try:
        return TurnSnapshotService().preview_revert(
            tenant_id=auth.tenant_id,
            conversation_id=conversation_id,
            message_id=message_id,
            workspace_root=root,
        )
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@router.post(
    "/{conversation_id}/revert",
    dependencies=[Depends(require_permissions("queries:run"))],
)
async def revert_to_message(
    conversation_id: uuid.UUID,
    payload: ConversationRevertRequest,
    auth: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> dict[str, Any]:
    """Selectively revert workspace files (and optionally rewind messages) to a turn snapshot."""
    from app.deepspace.services.context.conversation.turn_snapshots import TurnSnapshotService

    root = _resolve_chat_workspace_root(db, auth, settings, conversation_id)
    try:
        result = TurnSnapshotService().apply_revert(
            tenant_id=auth.tenant_id,
            conversation_id=conversation_id,
            message_id=payload.message_id,
            workspace_root=root,
            selected_paths=payload.selected_paths,
        )
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc

    rewound_count = 0
    if payload.rewind_messages:
        repo = DeepSpaceChatRepository(db)
        messages = repo.list_messages(
            tenant_id=auth.tenant_id,
            user_id=auth.user_id,
            conversation_id=conversation_id,
        )
        target_index = next(
            (idx for idx, msg in enumerate(messages) if msg.id == payload.message_id),
            None,
        )
        if target_index is not None:
            for msg in messages[target_index + 1 :]:
                if repo.delete_message(
                    tenant_id=auth.tenant_id,
                    conversation_id=conversation_id,
                    message_id=msg.id,
                    user_id=auth.user_id,
                ):
                    rewound_count += 1
            db.commit()

    return {**result, "rewound_messages": rewound_count}


@router.post(
    "/{conversation_id}/revert/undo",
    dependencies=[Depends(require_permissions("queries:run"))],
)
async def undo_last_revert(
    conversation_id: uuid.UUID,
    auth: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> dict[str, Any]:
    """Undo the last time-machine revert using the saved pre-revert workspace backup."""
    from app.deepspace.services.context.conversation.turn_snapshots import TurnSnapshotService

    root = _resolve_chat_workspace_root(db, auth, settings, conversation_id)
    try:
        return TurnSnapshotService().undo_revert(
            tenant_id=auth.tenant_id,
            conversation_id=conversation_id,
            workspace_root=root,
        )
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc


@router.get(
    "/{conversation_id}/recovery",
    dependencies=[Depends(require_permissions("queries:run"))],
)
async def get_conversation_recovery_state(
    conversation_id: uuid.UUID,
    auth: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> dict[str, Any]:
    """Return durable crash-recovery checkpoint state for a DeepSpace conversation."""
    from app.deepspace.services.context.execution.execution_claims import ExecutionClaimService

    _resolve_chat_workspace_root(db, auth, settings, conversation_id)
    return ExecutionClaimService().get_recovery_state(
        tenant_id=auth.tenant_id,
        conversation_id=conversation_id,
    )


@router.post(
    "/{conversation_id}/recovery/dismiss",
    dependencies=[Depends(require_permissions("queries:run"))],
)
async def dismiss_conversation_recovery_state(
    conversation_id: uuid.UUID,
    auth: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> dict[str, Any]:
    """Dismiss an interrupted crash-recovery checkpoint for a DeepSpace conversation."""
    from app.deepspace.services.context.execution.execution_claims import ExecutionClaimService

    _resolve_chat_workspace_root(db, auth, settings, conversation_id)
    return ExecutionClaimService().dismiss_recovery(
        tenant_id=auth.tenant_id,
        conversation_id=conversation_id,
    )


@router.post(
    "/{conversation_id}/handoff",
    dependencies=[Depends(require_permissions("queries:run"))],
)
async def handoff_conversation_workspace(
    conversation_id: uuid.UUID,
    payload: ConversationHandoffRequest,
    auth: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> dict[str, Any]:
    """Hand off or move a DeepSpace session to a new git worktree or another workspace/directory."""
    from app.deepspace.services.workspace.core.workspaces import (
        WorkspaceSelectionService,
        create_workspace,
        find_workspace,
    )
    from app.deepspace.services.workspace.core.worktree import WorktreeError, create_worktree

    mode = str(payload.mode or "").strip().lower()
    if mode not in {"worktree", "workspace", "directory"}:
        raise HTTPException(
            status_code=422, detail="mode must be worktree, workspace, or directory"
        )

    current_root = _resolve_chat_workspace_root(db, auth, settings, conversation_id)
    branch: str | None = None

    if mode == "worktree":
        try:
            wt = create_worktree(
                current_root,
                name=(payload.branch_name or "").strip() or None,
                base_ref=(payload.base_ref or "").strip() or None,
                settings=settings,
            )
        except WorktreeError as exc:
            raise HTTPException(status_code=400, detail=exc.message) from exc
        branch = wt.branch
        ws_name = (payload.target_name or "").strip() or wt.name
        workspace = create_workspace(
            settings,
            auth.tenant_id,
            auth.user_id,
            name=ws_name,
            path=wt.directory,
        )
    elif mode == "workspace":
        identifier = (payload.target_workspace_id or "").strip()
        if not identifier:
            raise HTTPException(status_code=422, detail="target_workspace_id is required")
        workspace = find_workspace(settings, auth.tenant_id, auth.user_id, identifier)
        if workspace is None:
            raise HTTPException(status_code=404, detail="Target workspace not found")
    else:
        target_path = (payload.target_path or "").strip()
        if not target_path:
            raise HTTPException(status_code=422, detail="target_path is required")
        ws_name = (payload.target_name or "").strip() or Path(target_path).name or "Workspace"
        workspace = create_workspace(
            settings,
            auth.tenant_id,
            auth.user_id,
            name=ws_name,
            path=target_path,
        )

    target_conv_id = conversation_id
    if payload.create_new_session:
        fork_result = await get_conversation_fork_service(settings).fork(
            db,
            auth=auth,
            conversation_id=conversation_id,
            title=f"Handoff: {workspace.name}",
            copy_files=False,
        )
        target_conv_id = fork_result.conversation_id

    WorkspaceSelectionService(db).set_workspace(
        tenant_id=auth.tenant_id,
        user_id=auth.user_id,
        conversation_id=target_conv_id,
        workspace=workspace.id,
    )

    summary_text = (payload.summary or "").strip()
    handoff_note = (
        f"Session handed off to workspace **{workspace.name}** (`{workspace.path}`)"
        + (f" on branch `{branch}`" if branch else "")
        + (f".\n\nHandoff summary:\n{summary_text}" if summary_text else ".")
    )
    repo = DeepSpaceChatRepository(db)
    repo.add_message(
        tenant_id=auth.tenant_id,
        conversation_id=target_conv_id,
        role="assistant",
        content=handoff_note,
        metadata_json={"surface": "deepspace", "kind": "workspace_handoff"},
    )
    db.commit()

    return {
        "conversation_id": str(target_conv_id),
        "forked": bool(payload.create_new_session),
        "workspace_id": workspace.id,
        "workspace_name": workspace.name,
        "workspace_path": str(workspace.path),
        "branch": branch,
        "handoff_summary": summary_text,
    }


@router.get(
    "/{conversation_id}/messages",
    response_model=ChatHistoryResponse,
    dependencies=[Depends(require_permissions("queries:run"))],
)
async def get_chat_history(
    conversation_id: uuid.UUID,
    auth: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
) -> ChatHistoryResponse:
    from app.deepspace.integrations.client_proxy import (
        INTERACTIVE_STORAGE_RPC_TIMEOUT_SECONDS,
        client_proxy_registry,
    )

    proxied_messages: list[MessageSchema] | None = None
    if client_proxy_registry.is_storage_connected(str(auth.tenant_id), str(auth.user_id)):
        try:
            data = await client_proxy_registry.db_proxy_call(
                str(auth.tenant_id),
                str(auth.user_id),
                "db.chats.get_chat_history",
                {"conversation_id": str(conversation_id), "user_id": str(auth.user_id)},
                timeout=INTERACTIVE_STORAGE_RPC_TIMEOUT_SECONDS,
                channel="storage",
            )
            proxied_messages = []
            for item in data:
                message = MessageSchema.model_validate(item)
                proxied_messages.append(
                    message.model_copy(
                        update={
                            "metadata_json": _safe_history_metadata(message.metadata_json),
                            "versions": [
                                version.model_copy(
                                    update={
                                        "metadata_json": _safe_history_metadata(
                                            version.metadata_json
                                        )
                                    }
                                )
                                for version in message.versions
                            ],
                        }
                    )
                )
        except Exception:  # noqa: BLE001
            # A suspended browser-side storage proxy must not hide the
            # server's durable chat history. Fall through to PostgreSQL,
            # which also contains the run/event journal used for reconnect.
            logger.warning(
                "DeepSpace storage proxy history read failed; using server history",
                exc_info=True,
            )

    # A connected proxy can be alive but briefly return an empty snapshot while
    # the server-side worker has already persisted the turn. Prefer the local
    # durable snapshot in that case when the conversation exists here.
    if proxied_messages == []:
        local_repo = DeepSpaceChatRepository(db)
        if (
            local_repo.get_conversation(
                tenant_id=auth.tenant_id,
                conversation_id=conversation_id,
                user_id=auth.user_id,
                kind=CONVERSATION_KIND,
            )
            is not None
        ):
            proxied_messages = None

    if proxied_messages is None:
        repo = DeepSpaceChatRepository(db)
        conversation = repo.get_conversation(
            tenant_id=auth.tenant_id,
            conversation_id=conversation_id,
            user_id=auth.user_id,
            kind=CONVERSATION_KIND,
        )
        if conversation is None:
            raise ApiError(
                code="CONVERSATION_NOT_FOUND",
                message="Conversation not found",
                status_code=404,
            )
        messages = repo.get_messages(
            tenant_id=auth.tenant_id,
            conversation_id=conversation_id,
            user_id=auth.user_id,
            kind=CONVERSATION_KIND,
        )
    else:
        messages = None
    runtime = DeepSpaceRuntimeStore(db)
    serialized_messages = proxied_messages or []
    if messages is not None:
        serialized_messages = [_serialize_message(item) for item in messages]
    elif proxied_messages is not None:
        # The browser storage proxy can be briefly stale while the worker has
        # already committed its assistant row and event journal. Merge the
        # server copy into the proxy snapshot before enrichment so a reload
        # cannot hide a completed thought timeline behind an older local row.
        try:
            server_repo = DeepSpaceChatRepository(db)
            server_conversation = server_repo.get_conversation(
                tenant_id=auth.tenant_id,
                conversation_id=conversation_id,
                user_id=auth.user_id,
                kind=CONVERSATION_KIND,
            )
            if server_conversation is not None:
                server_messages = [
                    _serialize_message(item)
                    for item in server_repo.get_messages(
                        tenant_id=auth.tenant_id,
                        conversation_id=conversation_id,
                        user_id=auth.user_id,
                        kind=CONVERSATION_KIND,
                    )
                ]
                server_by_id = {str(item.id): item for item in server_messages}
                merged: list[MessageSchema] = []
                for proxy_message in proxied_messages:
                    durable = server_by_id.pop(str(proxy_message.id), None)
                    if durable is None:
                        merged.append(proxy_message)
                        continue
                    # Keep client-owned text/versions when present, but let
                    # the server win for durable assistant metadata and any
                    # content that the proxy has not received yet.
                    merged.append(
                        proxy_message.model_copy(
                            update={
                                "content": (
                                    durable.content
                                    if durable.role == "assistant" and durable.content.strip()
                                    else proxy_message.content
                                ),
                                "metadata_json": {
                                    **(proxy_message.metadata_json or {}),
                                    **(durable.metadata_json or {}),
                                },
                                "versions": proxy_message.versions or durable.versions,
                                "active_version_id": proxy_message.active_version_id
                                or durable.active_version_id,
                                "active_version_index": proxy_message.active_version_index
                                or durable.active_version_index,
                                "version_count": proxy_message.version_count
                                or durable.version_count,
                            }
                        )
                    )
                merged.extend(server_by_id.values())
                serialized_messages = sorted(
                    merged,
                    key=lambda item: (str(item.created_at), str(item.id)),
                )
        except Exception:  # noqa: BLE001
            # A proxy-backed conversation may intentionally not exist in the
            # server database. Its local snapshot remains a valid fallback.
            logger.debug("DeepSpace durable history merge skipped", exc_info=True)
    for serialized in serialized_messages:
        if serialized.role == "assistant":
            try:
                assistant_message_id = uuid.UUID(str(serialized.id))
            except (TypeError, ValueError):
                # A malformed proxy record must not prevent the rest of the
                # conversation from loading.
                continue
            live_run = runtime.live_worker_run_for_message(
                tenant_id=auth.tenant_id,
                user_id=auth.user_id,
                conversation_id=conversation_id,
                assistant_message_id=assistant_message_id,
            )
            if serialized.metadata_json.get("status") == "streaming":
                serialized.metadata_json = {
                    **serialized.metadata_json,
                    "runtime_active": live_run is not None,
                }
                if live_run is None:
                    serialized.metadata_json["status"] = "ready"
                    serialized.metadata_json["runtime_state"] = "expired"
            durable_steps = runtime.history_steps_for_message(
                tenant_id=auth.tenant_id,
                user_id=auth.user_id,
                conversation_id=conversation_id,
                assistant_message_id=assistant_message_id,
            )
            if durable_steps:
                serialized.metadata_json = {
                    **serialized.metadata_json,
                    "agent_steps": durable_steps,
                }
            request_ids = [
                str(serialized.metadata_json.get("client_request_id") or "").strip(),
                str(serialized.metadata_json.get("retry_of_request_id") or "").strip(),
            ]
            request_ids = list(
                dict.fromkeys(request_id for request_id in request_ids if request_id)
            )
            if request_ids:
                durable_events = []
                for request_id in request_ids:
                    durable_events.extend(
                        load_events(
                            db,
                            tenant_id=auth.tenant_id,
                            user_id=auth.user_id,
                            conversation_id=conversation_id,
                            client_request_id=request_id,
                        )
                    )
                ordered_events = timeline_events(
                    sorted(durable_events, key=lambda event: event.created_at)
                )
                if ordered_events:
                    serialized.metadata_json = {
                        **serialized.metadata_json,
                        "timeline_events": ordered_events,
                    }
        # The list is already populated for both the proxy and PostgreSQL
        # paths; this loop only enriches each message in place.
    return ChatHistoryResponse(messages=serialized_messages)


@router.patch(
    "/{conversation_id}",
    response_model=ConversationSchema,
    dependencies=[Depends(require_permissions("queries:run"))],
)
async def update_conversation(
    conversation_id: uuid.UUID,
    payload: ConversationUpdate,
    auth: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
) -> ConversationSchema:
    repo = DeepSpaceChatRepository(db)
    if payload.title is None and payload.content_html is None:
        raise ApiError(
            code="INVALID_REQUEST",
            message="A title or note body is required.",
            status_code=400,
        )
    updated = repo.update_conversation(
        tenant_id=auth.tenant_id,
        conversation_id=conversation_id,
        user_id=auth.user_id,
        title=payload.title,
        content_html=payload.content_html,
        kind=CONVERSATION_KIND,
    )
    if not updated:
        raise ApiError(
            code="CONVERSATION_NOT_FOUND",
            message="Conversation not found",
            status_code=404,
        )
    db.commit()
    conversation = repo.get_conversation(
        tenant_id=auth.tenant_id,
        conversation_id=conversation_id,
        user_id=auth.user_id,
        kind=CONVERSATION_KIND,
    )
    if conversation is None:
        raise ApiError(
            code="CONVERSATION_NOT_FOUND",
            message="Conversation not found after update",
            status_code=404,
        )
    result = ConversationSchema.model_validate(conversation)
    await _publish_conversation_event(
        auth=auth, event_type="conversation.updated", conversation_id=conversation_id
    )
    return result


@router.post(
    "/{conversation_id}/append-content",
    response_model=ConversationSchema,
    dependencies=[Depends(require_permissions("queries:run"))],
)
async def append_conversation_content(
    conversation_id: uuid.UUID,
    payload: ConversationAppendContentRequest,
    auth: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
) -> ConversationSchema:
    """Append document text to the current user's active DeepSpace note."""
    repo = DeepSpaceChatRepository(db)
    conversation = repo.append_conversation_content(
        tenant_id=auth.tenant_id,
        conversation_id=conversation_id,
        user_id=auth.user_id,
        content_html=payload.content_html,
        title=payload.title,
        kind=CONVERSATION_KIND,
    )
    if conversation is None:
        raise ApiError(
            code="CONVERSATION_NOT_FOUND",
            message="Conversation not found",
            status_code=404,
        )
    db.commit()
    result = ConversationSchema.model_validate(conversation)
    await _publish_conversation_event(
        auth=auth, event_type="conversation.updated", conversation_id=conversation_id
    )
    return result


@router.delete(
    "/{conversation_id}",
    dependencies=[Depends(require_permissions("queries:run"))],
)
async def delete_conversation(
    conversation_id: uuid.UUID,
    auth: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> Response:
    repo = DeepSpaceChatRepository(db)
    conversation = repo.get_conversation(
        tenant_id=auth.tenant_id,
        conversation_id=conversation_id,
        user_id=auth.user_id,
        kind=CONVERSATION_KIND,
        for_update=True,
    )
    if conversation is None:
        raise ApiError(
            code="CONVERSATION_NOT_FOUND",
            message="Conversation not found",
            status_code=404,
        )

    DeepSpaceRuntimeStore(db).request_cancel(
        tenant_id=auth.tenant_id,
        user_id=auth.user_id,
        conversation_id=conversation_id,
        commit=False,
    )
    DeepSpaceTurnQueueStore(db).cancel_all_for_conversation(
        tenant_id=auth.tenant_id,
        user_id=auth.user_id,
        conversation_id=conversation_id,
        commit=False,
    )
    DeepSpaceContextCache().invalidate_conversation(
        tenant_id=auth.tenant_id,
        user_id=auth.user_id,
        conversation_id=conversation_id,
    )
    if not repo.delete_conversation(
        tenant_id=auth.tenant_id,
        conversation_id=conversation_id,
        user_id=auth.user_id,
        kind=CONVERSATION_KIND,
    ):
        raise ApiError(
            code="CONVERSATION_NOT_FOUND",
            message="Conversation not found",
            status_code=404,
        )
    db.commit()
    StorageService(settings).prune_unreferenced_blobs(tenant_id=auth.tenant_id)
    await _publish_conversation_event(
        auth=auth, event_type="conversation.deleted", conversation_id=conversation_id
    )
    return Response(status_code=204)


@router.post(
    "/bulk-delete",
    dependencies=[Depends(require_permissions("queries:run"))],
)
async def bulk_delete_conversations(
    payload: BulkDeleteRequest,
    auth: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> Response:
    runtime_store = DeepSpaceRuntimeStore(db)
    queue_store = DeepSpaceTurnQueueStore(db)
    for cid in payload.conversation_ids:
        runtime_store.request_cancel(
            tenant_id=auth.tenant_id,
            user_id=auth.user_id,
            conversation_id=cid,
            commit=False,
        )
        queue_store.cancel_all_for_conversation(
            tenant_id=auth.tenant_id,
            user_id=auth.user_id,
            conversation_id=cid,
            commit=False,
        )
    repo = DeepSpaceChatRepository(db)
    count = repo.bulk_delete_conversations(
        tenant_id=auth.tenant_id,
        conversation_ids=payload.conversation_ids,
        user_id=auth.user_id,
        kind=CONVERSATION_KIND,
    )
    db.commit()
    StorageService(settings).prune_unreferenced_blobs(tenant_id=auth.tenant_id)
    for conversation_id in payload.conversation_ids:
        await _publish_conversation_event(
            auth=auth, event_type="conversation.deleted", conversation_id=conversation_id
        )
    return Response(status_code=204, headers={"X-Deleted-Count": str(count)})
