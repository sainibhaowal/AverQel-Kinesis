from __future__ import annotations

from fastapi import Depends, Query

from .shared import (
    CONVERSATION_KIND,
    TEAM_TOOLS,
    AgentTeamError,
    AgentTeamService,
    Annotated,
    Any,
    ApiError,
    AuthContext,
    DeepSpaceWorkflowJob,
    HTTPException,
    MemoryFactSchema,
    MemoryPreferencesSchema,
    MemoryPreferencesUpdateRequest,
    MemoryRetentionReportSchema,
    MemoryUpdateRequest,
    MemoryWriteRequest,
    MessageSchema,
    PresetStateService,
    Request,
    Response,
    Session,
    Settings,
    StreamingResponse,
    VisualBlockUpdateRequest,
    WorkflowJobStore,
    _publish_conversation_event,
    _replace_visual_fence_content,
    _serialize_message,
    changed_file_projection,
    declared_deliverable_projection,
    delegation_tree,
    deployment_persona_state,
    durable_workflow_run_detail,
    durable_workflow_run_projection,
    fold_todos,
    get_auth_context,
    get_db,
    get_settings,
    goal_projection,
    is_admin_role,
    job_projection,
    monotonic,
    require_permissions,
    resolve_preset,
    router,
    select,
    stream_conversation_events,
    subagent_catalog_projection,
    tool_timeline,
    trajectory_projection,
    turn_boundary,
    uuid,
    validate_visual_block_payload,
    workflow_run_projection,
    workspace_skills,
)  # noqa: F401


@router.patch(
    "/{conversation_id}/messages/{message_id}/visual-block",
    response_model=MessageSchema,
    dependencies=[Depends(require_permissions("queries:run"))],
)
async def update_visual_block(
    conversation_id: uuid.UUID,
    message_id: uuid.UUID,
    payload: VisualBlockUpdateRequest,
    auth: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
) -> MessageSchema:
    """Persist an interactive chart/diagram/card edit as a message version.

    Visual edits use the same immutable message-version mechanism as text edits.
    The optional revision guard prevents an older browser tab from overwriting a
    newer edit after a reload or cross-device change.
    """

    try:
        validate_visual_block_payload(payload.block)
    except ValueError as exc:
        raise ApiError(code="INVALID_REQUEST", message=str(exc), status_code=422) from exc
    from app.deepspace.api.sessions import chats as _chats_facade

    repo = _chats_facade.DeepSpaceChatRepository(db)
    conversation = repo.get_conversation(
        tenant_id=auth.tenant_id,
        conversation_id=conversation_id,
        user_id=auth.user_id,
        kind=CONVERSATION_KIND,
        for_update=True,
    )
    if conversation is None:
        raise ApiError(code="MESSAGE_NOT_FOUND", message="Message not found.", status_code=404)
    message = repo.get_message_by_conversation(
        tenant_id=auth.tenant_id,
        conversation_id=conversation_id,
        user_id=auth.user_id,
        message_id=message_id,
        kind=CONVERSATION_KIND,
    )
    if message is None:
        raise ApiError(code="MESSAGE_NOT_FOUND", message="Message not found.", status_code=404)
    if message.role != "assistant":
        raise ApiError(
            code="INVALID_MESSAGE_ROLE",
            message="Only assistant visual blocks can be edited.",
            status_code=400,
        )
    metadata = dict(message.metadata_json or {})
    stored = metadata.get("visual_blocks")
    visual_blocks = dict(stored) if isinstance(stored, dict) else {}
    current = visual_blocks.get(payload.block_id)
    current_record = dict(current) if isinstance(current, dict) else {}
    current_revision = int(current_record.get("revision") or 0)
    if payload.expected_revision is not None and payload.expected_revision != current_revision:
        raise ApiError(
            code="VISUAL_BLOCK_EDIT_CONFLICT",
            message="This visual block changed in another session. Reload and apply your edit again.",
            status_code=409,
            details={"revision": current_revision, "block_id": payload.block_id},
        )
    next_revision = current_revision + 1
    previous_history = current_record.get("history")
    history = list(previous_history) if isinstance(previous_history, list) else []
    history.append({"revision": next_revision, "source": "chat", "at": str(monotonic())})
    next_block = {
        **payload.block,
        "id": payload.block.get("id") or payload.block_id,
        "block_id": payload.block_id,
        "revision": next_revision,
        "schema_version": int(payload.block.get("schema_version") or 1),
        "history": history,
    }
    visual_blocks[payload.block_id] = {
        "revision": next_revision,
        "schema_version": int(payload.block.get("schema_version") or 1),
        "block": next_block,
        "history": history,
    }
    next_metadata = {**metadata, "visual_blocks": visual_blocks}
    content = (
        message.active_version.content if message.active_version is not None else message.content
    )
    content = _replace_visual_fence_content(
        content,
        block_id=payload.block_id,
        block=next_block,
    )
    updated = repo.create_message_version(
        tenant_id=auth.tenant_id,
        conversation_id=conversation_id,
        message_id=message_id,
        user_id=auth.user_id,
        content=content,
        source_type="visual_edit",
        activate=True,
        metadata_json=next_metadata,
    )
    if updated is None:
        raise ApiError(code="MESSAGE_NOT_FOUND", message="Message not found.", status_code=404)
    db.commit()
    refreshed = repo.get_message_by_conversation(
        tenant_id=auth.tenant_id,
        user_id=auth.user_id,
        conversation_id=conversation_id,
        message_id=message_id,
        kind=CONVERSATION_KIND,
    )
    if refreshed is None:
        raise ApiError(code="MESSAGE_NOT_FOUND", message="Message not found.", status_code=404)
    await _publish_conversation_event(
        auth=auth,
        event_type="conversation.visual_block_updated",
        conversation_id=conversation_id,
        data={
            "message_id": str(message_id),
            "block_id": payload.block_id,
            "revision": next_revision,
        },
    )
    return _serialize_message(refreshed)


@router.patch(
    "/{conversation_id}/visual-block",
    response_model=MessageSchema,
    dependencies=[Depends(require_permissions("queries:run"))],
)
async def update_visual_block_by_id(
    conversation_id: uuid.UUID,
    payload: VisualBlockUpdateRequest,
    auth: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
) -> MessageSchema:
    """Update a visual block when a note/editor only knows its stable block id.

    The lookup is owner and tenant scoped, and the same revision guard used by
    the message-addressed endpoint prevents stale browser tabs from winning.
    """
    from app.deepspace.api.sessions import chats as _chats_facade

    repo = _chats_facade.DeepSpaceChatRepository(db)
    conversation = repo.get_conversation(
        tenant_id=auth.tenant_id,
        conversation_id=conversation_id,
        user_id=auth.user_id,
        kind=CONVERSATION_KIND,
        for_update=True,
    )
    if conversation is None:
        raise ApiError(
            code="VISUAL_BLOCK_NOT_FOUND",
            message="The visual block is no longer available in this conversation.",
            status_code=404,
        )
    _conversation_messages = repo.get_messages(
        tenant_id=auth.tenant_id,
        conversation_id=conversation_id,
        user_id=auth.user_id,
        kind=CONVERSATION_KIND,
    )
    for item in reversed(list(_conversation_messages)):
        if item.role != "assistant":
            continue
        metadata = item.metadata_json if isinstance(item.metadata_json, dict) else {}
        stored = metadata.get("visual_blocks")
        if isinstance(stored, dict) and payload.block_id in stored:
            return await update_visual_block(
                conversation_id=conversation_id,
                message_id=item.id,
                payload=payload,
                auth=auth,
                db=db,
            )
        active = item.active_version.content if item.active_version is not None else item.content
        structured_blocks = metadata.get("blocks")
        has_structured_block = isinstance(structured_blocks, list) and any(
            isinstance(block, dict)
            and (block.get("id") == payload.block_id or block.get("block_id") == payload.block_id)
            for block in structured_blocks
        )
        source_markdown = payload.block.get("source_markdown")
        source_is_present = isinstance(source_markdown, str) and source_markdown.strip() in str(
            active
        )
        if has_structured_block or source_is_present or payload.block_id in str(active):
            return await update_visual_block(
                conversation_id=conversation_id,
                message_id=item.id,
                payload=payload,
                auth=auth,
                db=db,
            )
    raise ApiError(
        code="VISUAL_BLOCK_NOT_FOUND",
        message="The visual block is no longer available in this conversation.",
        status_code=404,
    )


@router.post(
    "/{conversation_id}/btw",
    dependencies=[Depends(require_permissions("queries:run"))],
)
async def deepspace_ephemeral_btw(
    conversation_id: uuid.UUID,
    payload: dict[str, Any],
    auth: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> dict[str, Any]:
    """Answer an ephemeral /btw side question using DeepSpace conversation context."""
    from app.deepspace.api.sessions import chats as _chats_facade
    from app.system.services.btw_service import BtwRequestPayload, run_ephemeral_btw

    repo = _chats_facade.DeepSpaceChatRepository(db)
    conv = repo.get_conversation(
        tenant_id=auth.tenant_id,
        user_id=auth.user_id,
        conversation_id=conversation_id,
    )
    if conv is None:
        raise HTTPException(status_code=404, detail="Conversation not found")

    parsed = BtwRequestPayload.model_validate(payload)
    raw_messages = repo.list_messages(
        tenant_id=auth.tenant_id,
        conversation_id=conversation_id,
    )
    context_messages = [
        {"role": str(getattr(m, "role", "user")), "content": str(getattr(m, "content", ""))}
        for m in raw_messages
    ]
    workspace_id = getattr(conv, "workspace_id", None)
    ws_uuid = workspace_id if isinstance(workspace_id, uuid.UUID) else None
    return await run_ephemeral_btw(
        db=db,
        settings=settings,
        tenant_id=auth.tenant_id,
        user_id=auth.user_id,
        question=parsed.question,
        context_messages=context_messages,
        selected_text=parsed.selected_text,
        history=parsed.history,
        workspace_id=ws_uuid,
        surface="DeepSpace",
    )


@router.get("/memory/search", response_model=dict[str, Any])
async def search_memories(
    query: str = Query(..., min_length=1),
    auth: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    from app.deepspace.memory.memory_service import MemoryService

    results = await MemoryService(db).search_memories(
        tenant_id=auth.tenant_id, user_id=auth.user_id, query=query
    )
    return {"results": results}


@router.get("/memory", response_model=list[MemoryFactSchema])
async def list_memories(
    auth: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
) -> Any:
    from app.deepspace.memory.memory_service import MemoryService

    return await MemoryService(db).list_all_memories(tenant_id=auth.tenant_id, user_id=auth.user_id)


@router.post("/memory", response_model=MemoryFactSchema, status_code=201)
async def write_memory(
    payload: MemoryWriteRequest,
    auth: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    from app.deepspace.memory.memory_service import MemoryService

    memory_id = await MemoryService(db).store_fact(
        tenant_id=auth.tenant_id,
        user_id=auth.user_id,
        key=payload.key,
        value=payload.value,
        scope=payload.scope,
        tags=payload.tags,
        importance_score=payload.importance_score,
        confidence_score=payload.confidence_score,
        source="manual_memory",
        metadata_json=payload.metadata,
    )
    memory = await MemoryService(db).get_memory(
        tenant_id=auth.tenant_id, user_id=auth.user_id, memory_id=memory_id
    )
    if memory is None:
        raise ApiError(
            code="MEMORY_NOT_FOUND",
            message="Memory was not available after saving.",
            status_code=500,
        )
    return memory


@router.get("/memory/preferences", response_model=MemoryPreferencesSchema)
async def get_memory_preferences(
    auth: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
) -> dict[str, bool]:
    from app.deepspace.memory.memory_service import MemoryService

    return await MemoryService(db).get_preferences(tenant_id=auth.tenant_id, user_id=auth.user_id)


@router.patch("/memory/preferences", response_model=MemoryPreferencesSchema)
async def update_memory_preferences(
    payload: MemoryPreferencesUpdateRequest,
    auth: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
) -> dict[str, bool]:
    from app.deepspace.memory.memory_service import MemoryService

    return await MemoryService(db).update_preferences(
        tenant_id=auth.tenant_id,
        user_id=auth.user_id,
        automatic_capture_enabled=payload.automatic_capture_enabled,
        review_inferred_memories=payload.review_inferred_memories,
        memory_retrieval_enabled=payload.memory_retrieval_enabled,
    )


@router.patch("/memory/{memory_id}", response_model=MemoryFactSchema)
async def update_memory(
    memory_id: str,
    payload: MemoryUpdateRequest,
    auth: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    from app.deepspace.memory.memory_service import MemoryService

    memory = await MemoryService(db).update_memory(
        tenant_id=auth.tenant_id,
        user_id=auth.user_id,
        memory_id=memory_id,
        value=payload.value,
        scope=payload.scope,
        tags=payload.tags,
        importance_score=payload.importance_score,
        confidence_score=payload.confidence_score,
        metadata_json=payload.metadata,
    )
    if memory is None:
        raise ApiError(code="MEMORY_NOT_FOUND", message="Memory not found.", status_code=404)
    return memory


@router.post("/memory/{memory_id}/approve", response_model=MemoryFactSchema)
async def approve_memory_candidate(
    memory_id: str,
    auth: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    from app.deepspace.memory.memory_service import MemoryService

    memory = await MemoryService(db).approve_memory_candidate(
        tenant_id=auth.tenant_id, user_id=auth.user_id, memory_id=memory_id
    )
    if memory is None:
        raise ApiError(
            code="MEMORY_CANDIDATE_NOT_FOUND",
            message="Memory candidate not found.",
            status_code=404,
        )
    return memory


@router.delete("/memory/{memory_id}/candidate", status_code=204)
async def reject_memory_candidate(
    memory_id: str,
    auth: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
) -> Response:
    from app.deepspace.memory.memory_service import MemoryService

    deleted = await MemoryService(db).reject_memory_candidate(
        tenant_id=auth.tenant_id, user_id=auth.user_id, memory_id=memory_id
    )
    if not deleted:
        raise ApiError(
            code="MEMORY_CANDIDATE_NOT_FOUND",
            message="Memory candidate not found.",
            status_code=404,
        )
    return Response(status_code=204)


@router.delete("/memory/clear", status_code=204)
async def clear_personal_memory(
    auth: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
) -> Response:
    from app.deepspace.memory.memory_service import MemoryService

    await MemoryService(db).clear_personal_memories(tenant_id=auth.tenant_id, user_id=auth.user_id)
    return Response(status_code=204)


@router.delete("/memory/{key}")
async def forget_memory(
    key: str,
    auth: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
) -> Response:
    from app.deepspace.memory.memory_service import MemoryService

    success = await MemoryService(db).forget_memory(
        tenant_id=auth.tenant_id, user_id=auth.user_id, key=key
    )
    if not success:
        raise ApiError(
            code="MEMORY_NOT_FOUND",
            message=f"Memory key '{key}' not found.",
            status_code=404,
        )
    return Response(status_code=204)


@router.post("/memory/cleanup", response_model=dict[str, Any])
async def cleanup_memories(
    auth: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
) -> Any:
    from app.deepspace.memory.memory_service import MemoryService

    return await MemoryService(db).cleanup_duplicate_memories(
        tenant_id=auth.tenant_id, user_id=auth.user_id
    )


@router.post("/memory/cleanup-stale", response_model=dict[str, Any])
async def cleanup_stale_memories(
    auth: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
    retention_days: Annotated[int, Query(ge=1, le=3650)] = 7,
) -> Any:
    from app.deepspace.memory.memory_service import MemoryService

    return await MemoryService(db).cleanup_stale_memories(
        tenant_id=auth.tenant_id,
        user_id=auth.user_id,
        retention_days=retention_days,
    )


@router.get("/memory/retention", response_model=MemoryRetentionReportSchema)
async def evaluate_memory_retention(
    auth: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
    retention_days: Annotated[int, Query(ge=1, le=3650)] = 7,
) -> Any:
    from app.deepspace.memory.memory_service import MemoryService

    return await MemoryService(db).evaluate_memory_retention(
        tenant_id=auth.tenant_id,
        user_id=auth.user_id,
        retention_days=retention_days,
    )


@router.get("/memory/evaluation", response_model=MemoryRetentionReportSchema)
async def evaluate_memory_quality(
    auth: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
    sample_queries: Annotated[list[str] | None, Query()] = None,
) -> MemoryRetentionReportSchema:
    from app.deepspace.memory.memory_service import MemoryService

    report = await MemoryService(db).evaluate_memory_quality(
        tenant_id=auth.tenant_id,
        user_id=auth.user_id,
        sample_queries=sample_queries or None,
    )
    retention_days = report.get("session_retention_days") or 7
    report["retention_policy"] = {
        "session_retention_days": retention_days,
        "decay_half_life_days": report.get("retention_policy", {}).get(
            "decay_half_life_days", 120.0
        ),
    }
    report.setdefault("session_retention_days", retention_days)
    return MemoryRetentionReportSchema.model_validate(report)


@router.get(
    "/{conversation_id}/projection",
    dependencies=[Depends(require_permissions("queries:run"))],
)
def get_deepspace_projection(
    conversation_id: uuid.UUID,
    auth: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
    tool_limit: int = Query(default=200, ge=1, le=2_000),
) -> dict[str, Any]:
    """Read the conversation's turn, tool, delegation, and todo read models.

    The projections answer what the frontend needs without replaying every
    SSE frame: which turn and step are open, which tools ran, which child
    agents exist under the conversation, and what the standing todo list is.
    """
    boundary = turn_boundary(
        db,
        tenant_id=auth.tenant_id,
        user_id=auth.user_id,
        conversation_id=conversation_id,
    )
    return {
        "turn_boundary": {
            "open_turn": boundary.open_turn,
            "last_turn": boundary.last_turn,
            "open_step": boundary.open_step,
            "last_completed_step": boundary.last_completed_step,
            "completed_turns": boundary.completed_turns,
        },
        "tool_timeline": [
            entry.as_dict()
            for entry in tool_timeline(
                db,
                tenant_id=auth.tenant_id,
                user_id=auth.user_id,
                conversation_id=conversation_id,
                limit=tool_limit,
            )
        ],
        "delegation_tree": delegation_tree(
            db,
            tenant_id=auth.tenant_id,
            user_id=auth.user_id,
            conversation_id=conversation_id,
        ),
        "todos": fold_todos(
            db,
            tenant_id=auth.tenant_id,
            user_id=auth.user_id,
            conversation_id=conversation_id,
        ).as_dict(),
    }


@router.get(
    "/{conversation_id}/events",
    dependencies=[Depends(require_permissions("queries:run"))],
)
async def stream_conversation_events_route(
    conversation_id: uuid.UUID,
    request: Request,
    auth: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
    last_sequence: int = Query(default=0, ge=0),
) -> StreamingResponse:
    """Stream real-time events for a conversation via Server-Sent Events (SSE).

    The stream includes:
    - Subagent events: spawn, start, end, result, descriptor, preset
    - Job events: queued, started, completed, failed
    - File watch events: created, modified, deleted, moved
    - Tool events: call, result

    The stream uses Server-Sent Events (SSE) with automatic reconnection support.
    Clients should reconnect with the last received sequence number to avoid missing events.
    """
    return await stream_conversation_events(
        conversation_id=conversation_id,
        request=request,
        auth=auth,
        settings=settings,
        db=db,
        last_sequence=last_sequence,
    )


@router.get(
    "/{conversation_id}/agent-team",
    dependencies=[Depends(require_permissions("queries:run"))],
)
def get_conversation_agent_team(
    conversation_id: uuid.UUID,
    auth: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
    message_limit: int = Query(default=100, ge=1, le=200),
) -> dict[str, Any]:
    """Read the live named team and delegated children for one conversation.

    The endpoint is a read model for the DeepSpace Agent Team panel.  It uses
    the same durable team service as the model-facing tools and keeps the
    delegated-child catalogue alongside members and the shared task board.
    It does not create members or dispatch work; those actions remain owned by
    the team tools and their worker lifecycle.

    Args:
        conversation_id: The conversation whose team is shown.
        auth: The authenticated tenant and user.
        db: The request database session.
        message_limit: The number of recent team messages to include.

    Returns:
        The team feature state, lead descriptor, named members, messages,
        tasks, and delegated child runs.
    """
    service = AgentTeamService(db)
    members = service.list_members(
        tenant_id=auth.tenant_id,
        user_id=auth.user_id,
        conversation_id=conversation_id,
    )
    tasks = service.list_tasks(
        tenant_id=auth.tenant_id,
        user_id=auth.user_id,
        conversation_id=conversation_id,
    )
    messages = service.list_messages(
        tenant_id=auth.tenant_id,
        user_id=auth.user_id,
        conversation_id=conversation_id,
        limit=message_limit,
    )
    children = subagent_catalog_projection(
        db,
        tenant_id=auth.tenant_id,
        user_id=auth.user_id,
        conversation_id=conversation_id,
    )
    settings = get_settings()
    deployment_default = str(getattr(settings, "deepspace_default_preset", "") or "standard")
    preset_id, custom_settings = PresetStateService(db).effective_preset_entry(
        tenant_id=auth.tenant_id,
        user_id=auth.user_id,
        conversation_id=conversation_id,
        deployment_default=deployment_default,
    )
    resolution = resolve_preset(
        preset_id,
        settings=settings,
        custom_settings=custom_settings,
    )
    allowed_tools = resolution.tool_allowlist
    team_tools = [
        {
            "name": tool.name,
            "allowed": allowed_tools is None or tool.name in allowed_tools,
        }
        for tool in TEAM_TOOLS
    ]
    return {
        "enabled": service.is_team_enabled(
            tenant_id=auth.tenant_id,
            user_id=auth.user_id,
            conversation_id=conversation_id,
            deployment_default=bool(getattr(settings, "deepspace_agent_team_enabled", True)),
        ),
        "preset": preset_id,
        "team_tools": team_tools,
        "team_tools_available": all(tool["allowed"] for tool in team_tools),
        "max_members": int(getattr(settings, "deepspace_agent_team_max_members", 8)),
        "lead": {"name": "lead", "label": "DeepSpace lead", "kind": "lead"},
        "members": [member.as_dict() for member in members],
        "messages": [message.as_dict() for message in messages],
        "tasks": [task.as_dict() for task in tasks],
        "children": children["children"],
        "counts": {
            "members": len(members),
            "running_members": sum(member.state == "running" for member in members),
            "tasks": len(tasks),
            "active_tasks": sum(task.state in {"pending", "in_progress"} for task in tasks),
            "children": children["counts"],
        },
    }


@router.patch(
    "/{conversation_id}/agent-team",
    dependencies=[Depends(require_permissions("queries:run"))],
)
def update_conversation_agent_team(
    conversation_id: uuid.UUID,
    payload: dict[str, Any],
    auth: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """Update conversation-level agent team settings, such as enabling or disabling the team."""
    service = AgentTeamService(db)
    if "enabled" in payload:
        enabled = bool(payload["enabled"])
        service.set_team_enabled(
            tenant_id=auth.tenant_id,
            user_id=auth.user_id,
            conversation_id=conversation_id,
            enabled=enabled,
        )
    return get_conversation_agent_team(
        conversation_id=conversation_id,
        auth=auth,
        db=db,
    )


@router.post(
    "/{conversation_id}/agent-team/interrupt",
    dependencies=[Depends(require_permissions("queries:run"))],
)
def interrupt_conversation_agent_team_member(
    conversation_id: uuid.UUID,
    payload: dict[str, Any],
    auth: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """Interrupt a running member of the conversation's agent team."""
    service = AgentTeamService(db)
    target = str(
        payload.get("target") or payload.get("member_name") or payload.get("agent_id") or ""
    ).strip()
    if not target:
        raise HTTPException(status_code=400, detail="Missing target or member_name")
    try:
        member = service.interrupt_member(
            tenant_id=auth.tenant_id,
            user_id=auth.user_id,
            conversation_id=conversation_id,
            member_name=target,
        )
        return {"status": "ok", "member": member.as_dict()}
    except AgentTeamError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.get(
    "/{conversation_id}/goals",
    dependencies=[Depends(require_permissions("queries:run"))],
)
def get_conversation_goals(
    conversation_id: uuid.UUID,
    auth: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
) -> list[dict[str, Any]]:
    """Read the goals a conversation holds for the goal bar above the composer.

    The bar is read-only: a goal is created and advanced by the agent through
    the goal tool, so a client never invents one.  The route returns every
    goal in creation order with its phase, revision, and round counters.
    """
    return goal_projection(
        db,
        tenant_id=auth.tenant_id,
        user_id=auth.user_id,
        conversation_id=conversation_id,
    )


@router.post(
    "/{conversation_id}/goals/command",
    dependencies=[Depends(require_permissions("queries:run"))],
)
def run_conversation_goal_command(
    conversation_id: uuid.UUID,
    payload: dict[str, Any],
    auth: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """Run one human goal command without spending a model turn."""
    from app.deepspace.services.goals.goal_commands import GoalCommandError, execute_goal_command

    raw_input = str(payload.get("input") or payload.get("command") or "")
    if len(raw_input) > 8_000:
        raise HTTPException(status_code=422, detail="The goal command input is too long.")
    goal_name = str(payload.get("goal_name") or payload.get("goalName") or "").strip()
    if len(goal_name) > 120:
        raise HTTPException(status_code=422, detail="The goal name is too long.")
    try:
        outcome = execute_goal_command(
            db,
            tenant_id=auth.tenant_id,
            user_id=auth.user_id,
            conversation_id=conversation_id,
            raw_input=raw_input,
            goal_name=goal_name or None,
        )
    except GoalCommandError as exc:
        return {"success": False, "message": exc.message, "error_code": exc.code, "data": {}}
    return {
        "success": outcome.success,
        "message": outcome.message,
        "error_code": None,
        "data": outcome.data,
    }


@router.get(
    "/{conversation_id}/jobs",
    dependencies=[Depends(require_permissions("queries:run"))],
)
def get_conversation_jobs(
    conversation_id: uuid.UUID,
    auth: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
    limit: int = Query(default=100, ge=1, le=200),
) -> list[dict[str, Any]]:
    """Read the background jobs a conversation queued for the jobs panel.

    Turn jobs and artifact jobs are merged into one list ordered newest
    first, because the panel answers "what is this conversation still working
    on" without caring which table the job lives in.
    """
    return job_projection(
        db,
        tenant_id=auth.tenant_id,
        user_id=auth.user_id,
        conversation_id=conversation_id,
        limit=limit,
    )


@router.get(
    "/{conversation_id}/skills",
    dependencies=[Depends(require_permissions("queries:run"))],
)
def get_workspace_skills(
    conversation_id: uuid.UUID,
    auth: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
    query: str | None = Query(default=None, max_length=200),
    limit: int = Query(default=100, ge=1, le=200),
) -> list[dict[str, Any]]:
    """Read the skills a project workspace installs for the composer reference.

    The same rule the ``skill_list`` tool applies is applied here, so the
    composer's reference and the tool report the same skills.  One skill is a
    directory under ``.agents/skills`` that holds a ``SKILL.md``, a
    ``skill.md``, or a ``README.md``.
    """
    settings = get_settings()
    from app.core.averqel_home import is_averqel_desktop_runtime
    from app.deepspace.services.workspace.core.workspace_root import workspace_root_for

    workspace_root_for(settings, auth.tenant_id, auth.user_id, None)
    return workspace_skills(
        settings,
        tenant_id=auth.tenant_id,
        user_id=auth.user_id,
        query=query,
        limit=limit,
        include_shared=is_averqel_desktop_runtime(),
        for_user=True,
        for_admin=is_admin_role(auth.roles),
    )


@router.get(
    "/{conversation_id}/workflow-runs",
    dependencies=[Depends(require_permissions("queries:run"))],
)
def get_conversation_workflow_runs(
    conversation_id: uuid.UUID,
    auth: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
    limit: int = Query(default=50, ge=1, le=100),
    include_events: bool = Query(default=True),
) -> list[dict[str, Any]]:
    """Read the workflow runs a conversation started for the transcript card.

    A workflow run is one ``workflow_run`` call in the typed log.  The run's
    name, its outcome, and how long it took come from the same call and its
    result, so the transcript node and the list show the same numbers the
    model saw.
    """
    durable = durable_workflow_run_projection(
        db,
        tenant_id=auth.tenant_id,
        user_id=auth.user_id,
        conversation_id=conversation_id,
        limit=limit,
        include_events=include_events,
    )
    if durable:
        return durable
    return workflow_run_projection(
        db,
        tenant_id=auth.tenant_id,
        user_id=auth.user_id,
        conversation_id=conversation_id,
        limit=limit,
    )


@router.get(
    "/{conversation_id}/workflow-runs/{run_id}",
    dependencies=[Depends(require_permissions("queries:run"))],
)
def get_conversation_workflow_run(
    conversation_id: uuid.UUID,
    run_id: uuid.UUID,
    auth: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """Read one durable workflow handle and its live/replayed events."""
    projection = durable_workflow_run_detail(
        db,
        tenant_id=auth.tenant_id,
        user_id=auth.user_id,
        conversation_id=conversation_id,
        run_id=run_id,
    )
    if projection is None:
        raise HTTPException(status_code=404, detail="Workflow run not found")
    return projection


@router.post(
    "/{conversation_id}/workflow-runs/{run_id}/cancel",
    dependencies=[Depends(require_permissions("queries:run"))],
)
def cancel_conversation_workflow_run(
    conversation_id: uuid.UUID,
    run_id: uuid.UUID,
    auth: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """Request cancellation of one tenant-scoped workflow job."""
    job = db.execute(
        select(DeepSpaceWorkflowJob).where(
            DeepSpaceWorkflowJob.id == run_id,
            DeepSpaceWorkflowJob.tenant_id == auth.tenant_id,
            DeepSpaceWorkflowJob.user_id == auth.user_id,
            DeepSpaceWorkflowJob.conversation_id == conversation_id,
        )
    ).scalar_one_or_none()
    if job is None:
        raise HTTPException(status_code=404, detail="Workflow run not found")
    WorkflowJobStore(db).cancel(job)
    projection = durable_workflow_run_detail(
        db,
        tenant_id=auth.tenant_id,
        user_id=auth.user_id,
        conversation_id=conversation_id,
        run_id=run_id,
    )
    return projection or {"run_id": str(run_id), "status": "cancelled"}


@router.get(
    "/{conversation_id}/trajectory",
    dependencies=[Depends(require_permissions("queries:run"))],
)
def get_conversation_trajectory(
    conversation_id: uuid.UUID,
    auth: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
    max_turns: int = Query(default=100, ge=1, le=200),
) -> dict[str, Any]:
    """Read one conversation's timing ledger.

    Each turn reports when it opened, when it closed, and the steps it ran.
    Each step reports the tools it called and how long each took.  The
    duration a tool reports is the one the runtime measured; the wall time
    between its call event and its result event is reported beside it, so a
    queue wait is visible when it happens.
    """
    return trajectory_projection(
        db,
        tenant_id=auth.tenant_id,
        user_id=auth.user_id,
        conversation_id=conversation_id,
        max_turns=max_turns,
    )


@router.get(
    "/{conversation_id}/deliverables",
    dependencies=[Depends(require_permissions("queries:run"))],
)
def get_conversation_deliverables(
    conversation_id: uuid.UUID,
    auth: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
    limit: int = Query(default=200, ge=1, le=500),
) -> dict[str, Any]:
    """Read the files a conversation changed and the files it declared.

    The projection counts write tool calls from the typed log, because the
    log records the call and not the bytes it carried.  Declared deliverables
    are read from the worker's store when available and reconstructed from
    durable ``present`` tool events when the worker and API are separate
    processes.
    """
    changed = changed_file_projection(
        db,
        tenant_id=auth.tenant_id,
        user_id=auth.user_id,
        conversation_id=conversation_id,
        limit=limit,
    )
    declared = declared_deliverable_projection(
        conversation_id,
        db=db,
        tenant_id=auth.tenant_id,
        user_id=auth.user_id,
    )
    return {
        "changed_files": changed,
        "declared_deliverables": declared.get("declared", []),
        "turn_changes": declared.get("turn_changes", []),
        "store_available": declared.get("available", False),
    }


@router.get(
    "/{conversation_id}/subagents/catalog",
    dependencies=[Depends(require_permissions("queries:run"))],
)
def get_conversation_subagent_catalog(
    conversation_id: uuid.UUID,
    auth: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """Read one conversation's delegated children as a routing catalogue.

    The tree answers "who reported to whom".  The catalogue answers the
    question a follow-up message has to answer first: this child accepted one
    message and finished (``one-shot``), it accepted messages and is standing
    by (``continuable`` and idle), or it accepted messages and is working (it
    is queued, not refused).  Each child reports how many messages are still
    queued for it and whether a message from the caller would be accepted
    now.
    """
    return subagent_catalog_projection(
        db,
        tenant_id=auth.tenant_id,
        user_id=auth.user_id,
        conversation_id=conversation_id,
    )


@router.get(
    "/{conversation_id}/persona",
    dependencies=[Depends(require_permissions("queries:run"))],
)
def get_conversation_persona(
    conversation_id: uuid.UUID,
    auth: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
) -> dict[str, Any]:
    """Read the deployment persona's state for this conversation.

    The persona is a deployment-wide statement of who the agent is for this
    customer.  It is injected as one system section before every turn.  The
    route reports whether it is enabled, configured, and active, without
    returning the full statement to a client.
    """
    settings = get_settings()
    return deployment_persona_state(settings)


@router.get(
    "/{conversation_id}/open-in-app",
    dependencies=[Depends(require_permissions("queries:run"))],
)
def get_open_in_app_url(
    conversation_id: uuid.UUID,
    auth: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> dict[str, Any]:
    """Return the desktop app URL scheme for opening this conversation.

    The installed shell registers a custom URL scheme.  The frontend builds
    the link and offers it as a button in the conversation menu.
    """
    if not getattr(settings, "deepspace_open_in_app_enabled", True):
        return {"enabled": False, "url": None}
    return {
        "enabled": True,
        "url": f"averqel://conversation/{conversation_id}",
    }
