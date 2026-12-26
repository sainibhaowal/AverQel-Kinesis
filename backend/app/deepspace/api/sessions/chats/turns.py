from __future__ import annotations

from fastapi import Depends

from .shared import (
    CONVERSATION_KIND,
    SSE_HEADERS,
    Any,
    ApiError,
    AsyncIterator,
    AuthContext,
    DeepSpaceChatRepository,
    DeepSpaceChatService,
    DeepSpaceRuntimeStore,
    DeepSpaceTurnQueueStore,
    MessageEditRequest,
    MessageSchema,
    RateLimitService,
    RegenerateRequest,
    Request,
    Response,
    Session,
    Settings,
    StorageQuotaExceededError,
    StreamingResponse,
    _attachment_file_ids,
    _regeneration_source_snapshot,
    _serialize_message,
    aioredis,
    asyncio,
    channel_name,
    decode_live_event,
    dispatch_deepspace_turn_queue,
    event_name_from_frame,
    frames_after,
    get_auth_context,
    get_db,
    get_settings,
    is_terminal_event,
    latest_sequence,
    load_events,
    logger,
    managed_db_session,
    monotonic,
    normalize_reasoning_effort_value,
    require_permissions,
    router,
    run_deepspace_task,
    set_db_tenant_context,
    sse,
    uuid,
)  # noqa: F401


@router.delete(
    "/{conversation_id}/messages/{message_id}",
    dependencies=[Depends(require_permissions("queries:run"))],
)
async def delete_message(
    conversation_id: uuid.UUID,
    message_id: uuid.UUID,
    auth: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
) -> Response:
    repo = DeepSpaceChatRepository(db)
    message = repo.get_message_by_conversation(
        tenant_id=auth.tenant_id,
        user_id=auth.user_id,
        conversation_id=conversation_id,
        message_id=message_id,
        kind=CONVERSATION_KIND,
    )
    if message is None:
        raise ApiError(code="MESSAGE_NOT_FOUND", message="Message not found.", status_code=404)
    if message.role != "assistant":
        raise ApiError(
            code="INVALID_MESSAGE_ROLE",
            message="Only assistant messages can be deleted.",
            status_code=400,
        )
    repo.delete_message(
        tenant_id=auth.tenant_id,
        user_id=auth.user_id,
        conversation_id=conversation_id,
        message_id=message_id,
        kind=CONVERSATION_KIND,
    )
    db.commit()
    return Response(status_code=204)


@router.patch(
    "/{conversation_id}/messages/{message_id}",
    response_model=MessageSchema,
    dependencies=[Depends(require_permissions("queries:run"))],
)
async def edit_message(
    conversation_id: uuid.UUID,
    message_id: uuid.UUID,
    payload: MessageEditRequest,
    auth: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
) -> MessageSchema:
    repo = DeepSpaceChatRepository(db)
    user_message, assistant_message = repo.get_latest_turn_pair(
        tenant_id=auth.tenant_id,
        conversation_id=conversation_id,
        user_id=auth.user_id,
        kind=CONVERSATION_KIND,
    )
    if user_message is None or assistant_message is None or user_message.id != message_id:
        raise ApiError(
            code="MESSAGE_EDIT_NOT_ALLOWED",
            message="Only the latest user message can be edited.",
            status_code=409,
        )
    repo.create_message_version(
        tenant_id=auth.tenant_id,
        conversation_id=conversation_id,
        message_id=message_id,
        content=payload.content,
        metadata_json=user_message.metadata_json,
        source_type="user_edit",
        activate=True,
    )
    db.commit()
    message = repo.get_message_by_conversation(
        tenant_id=auth.tenant_id,
        user_id=auth.user_id,
        conversation_id=conversation_id,
        message_id=message_id,
        kind=CONVERSATION_KIND,
    )
    if message is None:
        raise ApiError(code="MESSAGE_NOT_FOUND", message="Message not found.", status_code=404)
    return _serialize_message(message)


@router.patch(
    "/{conversation_id}/messages/{message_id}/versions/{version_id}/activate",
    response_model=MessageSchema,
    dependencies=[Depends(require_permissions("queries:run"))],
)
async def activate_message_version(
    conversation_id: uuid.UUID,
    message_id: uuid.UUID,
    version_id: uuid.UUID,
    auth: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
) -> MessageSchema:
    repo = DeepSpaceChatRepository(db)
    message = repo.get_message_by_conversation(
        tenant_id=auth.tenant_id,
        user_id=auth.user_id,
        conversation_id=conversation_id,
        message_id=message_id,
        kind=CONVERSATION_KIND,
    )
    if message is None:
        raise ApiError(code="MESSAGE_NOT_FOUND", message="Message not found.", status_code=404)
    repo.activate_message_version(
        tenant_id=auth.tenant_id,
        conversation_id=conversation_id,
        message_id=message_id,
        version_id=version_id,
        user_id=auth.user_id,
    )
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
    return _serialize_message(refreshed)


@router.post(
    "/stream",
    dependencies=[Depends(require_permissions("queries:run"))],
)
async def stream_deepspace_chat(
    request: Request,
    auth: AuthContext = Depends(get_auth_context),
    settings: Settings = Depends(get_settings),
) -> StreamingResponse:
    raw_payload = await request.json()
    if not isinstance(raw_payload, dict):
        raise ApiError(
            code="INVALID_CHAT_REQUEST", message="Invalid chat request.", status_code=400
        )
    return await _stream_deepspace_chat_payload(
        raw_payload=raw_payload, request=request, auth=auth, settings=settings
    )


async def _stream_deepspace_chat_payload(
    *, raw_payload: dict[str, Any], request: Request, auth: AuthContext, settings: Settings
) -> StreamingResponse:
    prompt = str(raw_payload.get("message", ""))
    conversation_id_raw = raw_payload.get("conversation_id")
    conversation_id = uuid.UUID(str(conversation_id_raw)) if conversation_id_raw else None
    regenerate_message_id_raw = str(raw_payload.get("regenerate_message_id") or "").strip()
    regenerate_message_id: uuid.UUID | None = None
    regeneration_attachment_ids: list[str] = []
    if regenerate_message_id_raw:
        try:
            regenerate_message_id = uuid.UUID(regenerate_message_id_raw)
        except ValueError:
            raise ApiError(
                code="MESSAGE_NOT_FOUND", message="DeepSpace turn not found.", status_code=404
            ) from None
        if conversation_id is None:
            raise ApiError(
                code="REGENERATE_CONVERSATION_REQUIRED",
                message="A conversation is required to regenerate this response.",
                status_code=400,
            )
        with managed_db_session() as source_db:
            prompt, regeneration_attachment_ids = _regeneration_source_snapshot(
                source_db,
                auth=auth,
                conversation_id=conversation_id,
                assistant_message_id=regenerate_message_id,
            )
    resume_approval_id = str(raw_payload.get("resume_approval_id") or "").strip() or None
    resume_user_question_id = str(raw_payload.get("resume_user_question_id") or "").strip() or None
    resume_from_checkpoint = bool(raw_payload.get("resume_from_checkpoint"))
    if resume_from_checkpoint and conversation_id is not None and not prompt.strip():
        from app.deepspace.services.context.execution.execution_claims import ExecutionClaimService

        checkpoint_prompt = ExecutionClaimService().build_resume_instruction(
            tenant_id=auth.tenant_id,
            conversation_id=conversation_id,
        )
        if checkpoint_prompt:
            prompt = checkpoint_prompt
    if (
        not prompt.strip()
        and not resume_approval_id
        and not resume_user_question_id
        and regenerate_message_id is None
    ):

        async def empty_stream() -> AsyncIterator[str]:
            yield sse(
                "error",
                {"code": "EMPTY_MESSAGE", "message": "Message cannot be empty."},
            )

        return StreamingResponse(
            empty_stream(), media_type="text/event-stream", headers=SSE_HEADERS
        )
    client_request_id = str(raw_payload.get("client_request_id") or "").strip() or str(uuid.uuid4())
    reconnect = bool(raw_payload.get("reconnect", False))
    try:
        after_sequence = max(0, int(raw_payload.get("after_sequence") or 0))
    except (TypeError, ValueError):
        after_sequence = 0
    thinking_enabled = bool(raw_payload.get("thinking_enabled", False))
    run_now = bool(raw_payload.get("run_now", False))
    requested_preset = str(raw_payload.get("preset") or "").strip() or None
    requested_plan_mode = (
        bool(raw_payload["plan_mode"]) if isinstance(raw_payload.get("plan_mode"), bool) else None
    )
    reasoning_effort = normalize_reasoning_effort_value(
        str(raw_payload.get("reasoning_effort") or "").strip()
    )
    if run_now and conversation_id is not None:
        with managed_db_session() as run_now_db:
            set_db_tenant_context(run_now_db, auth.tenant_id)
            queue_store = DeepSpaceTurnQueueStore(run_now_db)
            queue_state = queue_store.state(
                tenant_id=auth.tenant_id,
                user_id=auth.user_id,
                conversation_id=conversation_id,
            )
            if not queue_state.paused:
                raise ApiError(
                    code="DEEPSPACE_QUEUE_NOT_PAUSED",
                    message="Run-now chat is available only while the queue is paused.",
                    status_code=409,
                )
            if queue_store.active_request_id(
                tenant_id=auth.tenant_id,
                user_id=auth.user_id,
                conversation_id=conversation_id,
            ):
                raise ApiError(
                    code="DEEPSPACE_QUEUE_STILL_RUNNING",
                    message="Wait for the active queued turn to stop before running a separate chat.",
                    status_code=409,
                )
    # Clarification answers are claimed synchronously, before a worker is
    # scheduled.  This is the ownership boundary: exactly one request may
    # advance an awaiting question; retries merely attach to that same run.
    question_claimed = False
    if not reconnect and not resume_approval_id and not resume_user_question_id:
        RateLimitService(settings).enforce_deepspace_user_limit(
            request=request,
            user_id=str(auth.user_id),
        )
        if conversation_id is not None:
            try:
                with managed_db_session() as queue_db:
                    set_db_tenant_context(queue_db, auth.tenant_id)
                    queue_store = DeepSpaceTurnQueueStore(queue_db)
                    queue_store.enqueue(
                        tenant_id=auth.tenant_id,
                        user_id=auth.user_id,
                        conversation_id=conversation_id,
                        client_request_id=client_request_id,
                        prompt=prompt,
                        regenerate_message_id=regenerate_message_id,
                        thinking_enabled=thinking_enabled,
                        reasoning_effort=reasoning_effort,
                        roles=sorted(auth.roles),
                        permissions=sorted(auth.permissions),
                        attachment_file_ids=(
                            regeneration_attachment_ids
                            if regenerate_message_id is not None
                            else _attachment_file_ids(raw_payload.get("attachment_file_ids"))
                        ),
                    )
            except StorageQuotaExceededError as exc:
                raise ApiError(
                    code="STORAGE_QUOTA_EXCEEDED",
                    message="Your workspace storage limit has been reached.",
                    status_code=413,
                    details={
                        "plan": exc.plan.id,
                        "storage_limit_bytes": exc.plan.storage_limit_bytes,
                        "usage_bytes": exc.usage_bytes,
                        "requested_bytes": exc.requested_bytes,
                    },
                ) from exc
            except ValueError as exc:
                raise ApiError(
                    code="CONVERSATION_NOT_FOUND", message=str(exc), status_code=404
                ) from exc
            except OverflowError as exc:
                raise ApiError(
                    code="DEEPSPACE_QUEUE_FULL", message=str(exc), status_code=409
                ) from exc
    elif conversation_id is not None and resume_user_question_id:
        with managed_db_session() as resume_db:
            set_db_tenant_context(resume_db, auth.tenant_id)
            runtime = DeepSpaceRuntimeStore(resume_db)
            claim = runtime.claim_user_question(
                tenant_id=auth.tenant_id,
                user_id=auth.user_id,
                conversation_id=conversation_id,
                question_id=resume_user_question_id,
                answer=prompt,
            )
            if claim is None:
                # A stale card must never create another worker or show a
                # provider failure. The browser will refresh durable history.
                active_request_id = DeepSpaceTurnQueueStore(resume_db).active_request_id(
                    tenant_id=auth.tenant_id,
                    user_id=auth.user_id,
                    conversation_id=conversation_id,
                )
                if active_request_id:
                    client_request_id = active_request_id
            elif claim.claimed:
                DeepSpaceChatRepository(resume_db).add_message(
                    tenant_id=auth.tenant_id,
                    conversation_id=conversation_id,
                    role="user",
                    content=prompt,
                    metadata_json={
                        "answer_to_question_id": resume_user_question_id,
                        "client_request_id": client_request_id,
                    },
                )
                resumed_request_id = DeepSpaceTurnQueueStore(resume_db).resume_paused(
                    tenant_id=auth.tenant_id,
                    user_id=auth.user_id,
                    conversation_id=conversation_id,
                    commit=False,
                )
                if resumed_request_id:
                    client_request_id = resumed_request_id
                    # A paused run deliberately keeps its request id. Start
                    # this new browser subscription after the old terminal
                    # `awaiting_user` frame; replaying it would immediately
                    # close the SSE reader before continuation events arrive.
                    after_sequence = max(
                        after_sequence,
                        latest_sequence(
                            resume_db,
                            tenant_id=auth.tenant_id,
                            user_id=auth.user_id,
                            conversation_id=conversation_id,
                            client_request_id=client_request_id,
                        ),
                    )
                question_claimed = True
                resume_db.commit()
            else:
                active_request_id = DeepSpaceTurnQueueStore(resume_db).active_request_id(
                    tenant_id=auth.tenant_id,
                    user_id=auth.user_id,
                    conversation_id=conversation_id,
                )
                if active_request_id:
                    client_request_id = active_request_id
    elif conversation_id is not None and resume_approval_id:
        # Keep the paused turn's stream key and queue slot when a user answers
        # a clarification or approves an action.  A new id would leave the
        # original paused record active forever and block following messages.
        with managed_db_session() as queue_db:
            set_db_tenant_context(queue_db, auth.tenant_id)
            resumed_request_id = DeepSpaceTurnQueueStore(queue_db).resume_paused(
                tenant_id=auth.tenant_id,
                user_id=auth.user_id,
                conversation_id=conversation_id,
            )
            if resumed_request_id:
                client_request_id = resumed_request_id
                # See the clarification-resume cursor above. Approval
                # continuations use the same durable stream and must not
                # replay their old terminal pause event into a new live
                # subscription.
                after_sequence = max(
                    after_sequence,
                    latest_sequence(
                        queue_db,
                        tenant_id=auth.tenant_id,
                        user_id=auth.user_id,
                        conversation_id=conversation_id,
                        client_request_id=client_request_id,
                    ),
                )

    async def iterator() -> AsyncIterator[str]:
        redis_client = aioredis.from_url(settings.redis_url, decode_responses=True)
        pubsub = redis_client.pubsub()
        last_sequence = after_sequence
        try:
            await pubsub.subscribe(channel_name(client_request_id))
            try:
                if (
                    conversation_id is not None
                    and not run_now
                    and not resume_approval_id
                    and not resume_user_question_id
                ):
                    dispatch_deepspace_turn_queue.apply_async(
                        kwargs={
                            "tenant_id": str(auth.tenant_id),
                            "user_id": str(auth.user_id),
                            "conversation_id": str(conversation_id),
                        }
                    )
                elif resume_user_question_id and not question_claimed:
                    # The answer was already accepted by another request.
                    # Subscribe/replay its durable stream; never execute a
                    # second continuation merely to report stale state.
                    yield sse(
                        "done",
                        {
                            "conversation_id": str(conversation_id),
                            "status": "running",
                            "reconnected": True,
                        },
                    )
                    return
                else:
                    run_deepspace_task.apply_async(
                        kwargs={
                            "tenant_id": str(auth.tenant_id),
                            "user_id": str(auth.user_id),
                            "roles": sorted(auth.roles),
                            "permissions": sorted(auth.permissions),
                            "conversation_id": (str(conversation_id) if conversation_id else None),
                            "prompt": prompt,
                            "client_request_id": client_request_id,
                            "thinking_enabled": thinking_enabled,
                            "reasoning_effort": reasoning_effort,
                            "attachment_file_ids": _attachment_file_ids(
                                raw_payload.get("attachment_file_ids")
                            ),
                            "resume_approval_id": resume_approval_id,
                            "resume_user_question_id": resume_user_question_id,
                            **(
                                {"preset": requested_preset}
                                if requested_preset and conversation_id is None
                                else {}
                            ),
                            **(
                                {"plan_mode": requested_plan_mode}
                                if requested_plan_mode is not None and conversation_id is None
                                else {}
                            ),
                        }
                    )
            except Exception:  # noqa: BLE001
                logger.exception("Failed to enqueue detached DeepSpace run")
                yield sse(
                    "error",
                    {
                        "code": "DEEPSPACE_QUEUE_UNAVAILABLE",
                        "message": "DeepSpace could not start this response. Please retry.",
                    },
                )
                return

            async def read_replay() -> list[tuple[int, str]]:
                """Read durable gaps without holding a DB session open."""
                if conversation_id is None:
                    return []
                # PostgreSQL is the replay source of truth. Materialize plain
                # tuples while the session is open; ORM rows are detached when
                # managed_db_session() exits.
                with managed_db_session() as replay_db:
                    stored = load_events(
                        replay_db,
                        tenant_id=auth.tenant_id,
                        user_id=auth.user_id,
                        conversation_id=conversation_id,
                        client_request_id=client_request_id,
                        after_sequence=last_sequence,
                    )
                    replay_frames = frames_after(stored, after_sequence=last_sequence)
                return replay_frames

            terminal = False
            last_replay_at = 0.0
            replay_interval_seconds = 1.0
            replay_frames = await read_replay()
            last_replay_at = monotonic()
            for sequence, frame in replay_frames:
                last_sequence = sequence
                yield frame
                terminal = is_terminal_event(event_name_from_frame(frame))
                if terminal:
                    return

            while not terminal:
                # Redis is the low-latency path. A low-frequency durable gap
                # check preserves recovery if Redis drops a message while the
                # stream is otherwise quiet, without querying PostgreSQL for
                # every provider chunk.
                if (
                    conversation_id is not None
                    and monotonic() - last_replay_at >= replay_interval_seconds
                ):
                    replay_frames = await read_replay()
                    last_replay_at = monotonic()
                    for sequence, frame in replay_frames:
                        last_sequence = sequence
                        yield frame
                        terminal = is_terminal_event(event_name_from_frame(frame))
                        if terminal:
                            return
                message = await pubsub.get_message(
                    ignore_subscribe_messages=True,
                    timeout=1.0,
                )
                if message is None:
                    if (
                        conversation_id is not None
                        and monotonic() - last_replay_at >= replay_interval_seconds
                    ):
                        replay_frames = await read_replay()
                        last_replay_at = monotonic()
                        for sequence, frame in replay_frames:
                            last_sequence = sequence
                            yield frame
                            terminal = is_terminal_event(event_name_from_frame(frame))
                            if terminal:
                                return
                    yield ": keep-alive\n\n"
                    await asyncio.sleep(0)
                    continue
                decoded = decode_live_event(str(message.get("data") or ""))
                if decoded is None:
                    continue
                sequence, frame = decoded
                if sequence <= last_sequence:
                    continue
                if is_terminal_event(event_name_from_frame(frame)):
                    # Terminal frames are published only after durable flush by
                    # the worker. Replay any Redis gap before exposing the
                    # terminal frame to the browser.
                    replay_frames = await read_replay()
                    last_replay_at = monotonic()
                    for replay_sequence, replay_frame in replay_frames:
                        last_sequence = replay_sequence
                        yield replay_frame
                        terminal = is_terminal_event(event_name_from_frame(replay_frame))
                        if terminal:
                            return
                last_sequence = sequence
                yield frame
                terminal = is_terminal_event(event_name_from_frame(frame))
        finally:
            try:
                await pubsub.unsubscribe(channel_name(client_request_id))
                await pubsub.close()
                await redis_client.close()
            except Exception:  # noqa: BLE001
                logger.debug("DeepSpace detached stream cleanup failed", exc_info=True)

    return StreamingResponse(iterator(), media_type="text/event-stream", headers=SSE_HEADERS)


@router.post(
    "/{conversation_id}/messages/{message_id}/regenerate/stream",
    dependencies=[Depends(require_permissions("queries:run"))],
)
async def regenerate_message_stream(
    conversation_id: uuid.UUID,
    message_id: uuid.UUID,
    payload: RegenerateRequest,
    request: Request,
    auth: AuthContext = Depends(get_auth_context),
    settings: Settings = Depends(get_settings),
) -> StreamingResponse:
    return await _stream_deepspace_chat_payload(
        raw_payload={
            "message": "",
            "conversation_id": str(conversation_id),
            "client_request_id": payload.client_request_id,
            "thinking_enabled": payload.thinking_enabled,
            "reasoning_effort": payload.reasoning_effort,
            "regenerate_message_id": str(message_id),
        },
        request=request,
        auth=auth,
        settings=settings,
    )


@router.post(
    "/{conversation_id}/messages/{message_id}/edit-and-regenerate/stream",
    dependencies=[Depends(require_permissions("queries:run"))],
)
async def edit_and_regenerate_stream(
    conversation_id: uuid.UUID,
    message_id: uuid.UUID,
    request: Request,
    auth: AuthContext = Depends(get_auth_context),
    db: Session = Depends(get_db),
    settings: Settings = Depends(get_settings),
) -> StreamingResponse:
    raw_payload = await request.json()
    content = str(raw_payload.get("content", ""))
    client_request_id = str(raw_payload.get("client_request_id") or "").strip() or None
    repo = DeepSpaceChatRepository(db)
    edited = repo.create_message_version(
        tenant_id=auth.tenant_id,
        conversation_id=conversation_id,
        message_id=message_id,
        user_id=auth.user_id,
        content=content,
    )
    if edited is None:
        raise ApiError(
            code="MESSAGE_NOT_FOUND",
            message="DeepSpace message not found.",
            status_code=404,
        )
    latest_user, assistant = repo.get_latest_turn_pair(
        tenant_id=auth.tenant_id,
        conversation_id=conversation_id,
        user_id=auth.user_id,
    )
    if latest_user is None or assistant is None or latest_user.id != message_id:
        raise ApiError(
            code="MESSAGE_EDIT_NOT_ALLOWED",
            message="Only the latest user message can be edited.",
            status_code=409,
        )
    repo.create_message_version(
        tenant_id=auth.tenant_id,
        conversation_id=conversation_id,
        message_id=assistant.id,
        user_id=auth.user_id,
        content="",
        source_type="edit_regenerate",
        activate=True,
    )
    db.commit()
    service = DeepSpaceChatService(db=db, settings=settings)

    reasoning_effort = normalize_reasoning_effort_value(
        str(raw_payload.get("reasoning_effort") or "").strip()
    )

    async def iterator() -> AsyncIterator[str]:
        async for chunk in service.stream_turn(
            auth=auth,
            conversation_id=conversation_id,
            prompt=content,
            existing_assistant_message_id=assistant.id,
            client_request_id=client_request_id,
            thinking_enabled=bool(raw_payload.get("thinking_enabled", True)),
            reasoning_effort=reasoning_effort,
            request=request,
        ):
            yield chunk

    return StreamingResponse(iterator(), media_type="text/event-stream", headers=SSE_HEADERS)
