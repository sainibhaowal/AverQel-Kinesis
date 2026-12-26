from __future__ import annotations

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from app.deepspace.services.tools._base import ToolContext


from .shared import (
    CHILD_STATUS_COMPLETED,
    CHILD_STATUS_IDLE,
    CHILD_STATUS_RUNNING,
    FORCE_SUMMARY_CHILD_TOOL_REPEATS,
    MAX_CHILD_IMAGE_COUNT,
    MAX_CHILD_IMAGE_DATA_URL_CHARS,
    MAX_IDENTICAL_CHILD_TOOL_REPEATS,
    MAX_RESULT_CHARS,
    MAX_TASK_CHARS,
    MCP_BROKER_TOOL,
    MCP_BROKER_TOOL_NAMES,
    SUBAGENT_MODEL_MESSAGE,
    SUBAGENT_THINKING,
    TOOL_CALL,
    TOOL_RESULT,
    UTC,
    Any,
    Awaitable,
    Callable,
    ChatGenerateRequest,
    DeepSpaceSubagentRun,
    MCPToolBroker,
    ProviderRequestError,
    SessionEventStore,
    SubagentOutcome,
    _effective_child_max_rounds,
    _emit_child_activity,
    _history_entries,
    _normalize_child_tool_names,
    _parent_allowed_tools,
    _record_turn_exchange,
    asyncio,
    child_is_teammate,
    child_tool_names,
    contextlib,
    datetime,
    effective_delegation_depth,
    generate_uuid7_with_fallback,
    json,
    logger,
    plan_execution_batches,
    redact_reasoning_text,
    requires_connected_service_action,
    requires_tool_execution,
    supports_required_tool_choice,
    time,
    tool_filter_for_child,
    uses_deepseek_reasoning_protocol,
    uuid,
)  # noqa: F401  # noqa: F401
from .streaming import (
    _child_system_messages,
    _ChildTurnCancelledError,
    _parse_arguments,
    _stream_child_provider_turn,
    _tool_result_content,
    build_child_descriptor,
    resolve_child_candidate,
)  # noqa: F401


async def run_child_turn(
    *,
    context: ToolContext,
    child: DeepSpaceSubagentRun,
    task: str,
    inherited_history: list[dict[str, Any]] | None = None,
    tool_names: list[str] | None = None,
    images: list[str] | None = None,
    poll_messages: Callable[[], Awaitable[list[dict[str, Any]]]] | None = None,
) -> SubagentOutcome:
    """Run one delegated child turn to completion.

    Args:
        context: The calling request's tool context.
        child: The durable child record.
        task: The task the child was given.
        inherited_history: The history prefix a forked child starts from.
        tool_names: The tools the child may call; resolved from the registry
            when omitted.
        images: Validated image data URLs attached to the initial child input.
        poll_messages: Optional durable inbox reader checked between provider
            rounds, allowing a queued message to steer the next round.

    Returns:
        The outcome of the turn.
    """
    from app.deepspace.services.chat_service import NATIVE_TOOL_REGISTRY
    from app.deepspace.services.tools import unavailable_tool_names

    trimmed_task = str(task or "").strip()[:MAX_TASK_CHARS]
    if not trimmed_task:
        return SubagentOutcome(
            text="", stop_reason="error", diagnostic="The delegated task was empty."
        )
    if child.mode == "continuable":
        from app.deepspace.services.subagents.orchestration.subagent_cold_resume import (
            apply_cold_resume_composition,
            cold_resume_from_db_row,
        )

        resumed = cold_resume_from_db_row(child)
        if not resumed.success:
            return SubagentOutcome(
                text="",
                stop_reason="error",
                diagnostic=resumed.error or "The child descriptor could not be restored.",
            )
        apply_cold_resume_composition(child, resumed)
    executor = context.native_executor
    if executor is None:
        return SubagentOutcome(
            text="",
            stop_reason="error",
            diagnostic="The delegated child has no tool executor.",
        )
    connected_service_tool_required = requires_connected_service_action(
        trimmed_task, dict(context.mcp_bindings)
    )
    tool_call_required = requires_tool_execution(trimmed_task) or connected_service_tool_required
    names = (
        tool_names
        if tool_names is not None
        else child_tool_names(
            NATIVE_TOOL_REGISTRY,
            child,
            max_depth=effective_delegation_depth(context),
            allowed_names=_parent_allowed_tools(context),
            teammate=child_is_teammate(context, child),
        )
    )
    names = [name for name in names if name not in unavailable_tool_names(context.settings)]
    allowed = _parent_allowed_tools(context)
    child_restriction = tool_filter_for_child(child)
    raw_child_allow = set(child_restriction["allow"])
    child_allow = _normalize_child_tool_names(child_restriction["allow"])
    child_deny = _normalize_child_tool_names(child_restriction["deny"])
    explicit_mcp_allow = any(
        name in context.mcp_bindings or "__" in name for name in raw_child_allow
    )
    can_use_mcp = (
        bool(context.mcp_bindings)
        and (allowed is None or bool(set(allowed).intersection(MCP_BROKER_TOOL_NAMES)))
        and (not child_allow or MCP_BROKER_TOOL in child_allow or explicit_mcp_allow)
        and MCP_BROKER_TOOL not in child_deny
    )
    if tool_names is not None:
        can_use_mcp = can_use_mcp and MCP_BROKER_TOOL in set(tool_names)
    if can_use_mcp and MCP_BROKER_TOOL not in names:
        names.append(MCP_BROKER_TOOL)
    if not context.web_search_options:
        names = [name for name in names if name != "web_search"]
    definitions = [
        NATIVE_TOOL_REGISTRY.emit(name) for name in names if name not in MCP_BROKER_TOOL_NAMES
    ]
    if can_use_mcp:
        definitions.extend(MCPToolBroker.compact_definitions())
    for definition in definitions:
        function = definition.get("function") if isinstance(definition, dict) else None
        parameters = function.get("parameters") if isinstance(function, dict) else None
        properties = parameters.get("properties") if isinstance(parameters, dict) else None
        if (
            isinstance(function, dict)
            and function.get("name") == "web_search"
            and isinstance(properties, dict)
            and isinstance(properties.get("provider"), dict)
        ):
            properties["provider"]["enum"] = sorted(context.web_search_options)
    messages: list[dict[str, Any]] = await _child_system_messages(context, child)
    for entry in inherited_history or []:
        if isinstance(entry, dict) and entry.get("role") in {"user", "assistant", "system"}:
            messages.append({"role": entry["role"], "content": str(entry.get("content") or "")})
    # A continued child keeps its own earlier exchanges, so a follow-up turn
    # answers in the context the child already built.
    for entry in _history_entries(child.turn_history):
        messages.append({"role": entry["role"], "content": entry["content"]})
    messages.append({"role": "user", "content": trimmed_task})
    task_parts = [trimmed_task]
    request_images: list[str] = []
    image_chars = 0

    def add_images(values: object) -> None:
        nonlocal image_chars
        if not isinstance(values, list):
            return
        for value in values:
            if not isinstance(value, str) or not value.startswith("data:image/"):
                continue
            if len(request_images) >= MAX_CHILD_IMAGE_COUNT:
                break
            if image_chars + len(value) > MAX_CHILD_IMAGE_DATA_URL_CHARS:
                break
            request_images.append(value)
            image_chars += len(value)

    def append_incoming_messages(incoming_messages: list[dict[str, Any]]) -> None:
        for incoming in incoming_messages:
            content = str(incoming.get("message") or "").strip()
            incoming_images = incoming.get("images")
            if not content and not incoming_images:
                continue
            remaining_chars = max(0, MAX_TASK_CHARS - sum(map(len, task_parts)))
            content = content[:remaining_chars] if remaining_chars else ""
            if not content and incoming_images:
                content = "Please inspect the attached image."
            if not content:
                continue
            messages.append({"role": "user", "content": content})
            task_parts.append(content)
            add_images(incoming_images)

    add_images(images)
    try:
        candidate = resolve_child_candidate(context, child, requires_tools=tool_call_required)
    except RuntimeError as exc:
        return SubagentOutcome(text="", stop_reason="error", diagnostic=str(exc))
    try:
        provider = context.provider_registry.get_chat_provider_from_selection(candidate)
    except Exception as exc:  # noqa: BLE001
        return SubagentOutcome(
            text="",
            stop_reason="error",
            diagnostic=f"The child's chat provider could not be initialized: {exc}",
        )
    provider_supports_tools = bool(getattr(provider, "supports_tool_calling", True))
    if tool_call_required and (not definitions or not provider_supports_tools):
        reason = (
            "The selected child model does not support structured tool calls."
            if not provider_supports_tools
            else "The child has no tools permitted for this task."
        )
        return SubagentOutcome(
            text="",
            stop_reason="error",
            diagnostic=f"{reason} No live check was performed.",
        )
    called_tools: list[str] = []
    repeated_call_counts: dict[str, int] = {}
    effective_max_rounds = _effective_child_max_rounds(context)
    force_final_summary = False
    rounds = 0
    answer = ""
    tool_call_recovery_retries = 0
    tool_requirement_satisfied = False
    _emit_child_activity(
        context,
        {
            "event": "subagent_activity",
            "kind": "start",
            "subagent_id": str(child.id),
            "label": child.label,
            "mode": child.mode,
            "mission": trimmed_task[:500],
            "depth": int(child.delegation_depth or 1),
            "started_at": datetime.now(UTC).isoformat(),
        },
    )
    while rounds < effective_max_rounds:
        rounds += 1
        if context.cancel_check is not None and context.cancel_check():
            if answer.strip():
                _record_turn_exchange(
                    child, task="\n\n".join(task_parts), answer=answer[:MAX_RESULT_CHARS]
                )
            _emit_child_activity(
                context,
                {
                    "event": "subagent_activity",
                    "kind": "end",
                    "subagent_id": str(child.id),
                    "label": child.label,
                    "mode": child.mode,
                    "status": "cancelled",
                    "stop_reason": "cancelled",
                    "rounds": rounds,
                    "tool_calls": len(called_tools),
                    "summary": answer[:8000],
                    "completed_at": datetime.now(UTC).isoformat(),
                },
            )
            return SubagentOutcome(
                text=answer[:MAX_RESULT_CHARS],
                stop_reason="cancelled",
                diagnostic="The delegated child was cancelled.",
                rounds=rounds,
                tool_calls=len(called_tools),
                called_tools=called_tools,
            )
        if poll_messages is not None:
            append_incoming_messages(await poll_messages())
        supports_live_steering = poll_messages is not None and callable(
            getattr(provider, "stream_generate_events", None)
        )
        allow_tools_this_round = (
            bool(definitions)
            and not force_final_summary
            and (rounds < effective_max_rounds or effective_max_rounds == 1)
        )
        if force_final_summary or (effective_max_rounds > 1 and rounds == effective_max_rounds):
            allow_tools_this_round = False
        raw_effort = str(child.reasoning_effort or "").strip() or None
        child_reasoning_effort = (
            None
            if raw_effort is None or raw_effort.lower() in {"auto", "off", "none"}
            else raw_effort
        )
        child_reasoning_enabled = (raw_effort.lower() != "off" if raw_effort else False) or bool(
            getattr(context, "thinking_enabled", False)
        )
        request = ChatGenerateRequest(
            model=candidate.model_name,
            messages=messages,
            temperature=0.2,
            max_tokens=None,
            base_url=candidate.base_url or "",
            api_key=candidate.api_key,
            stream=supports_live_steering,
            reasoning_enabled=child_reasoning_enabled,
            reasoning_effort=child_reasoning_effort,
            images=list(request_images) or None,
            tools=(definitions if allow_tools_this_round else None),
            tool_choice=(
                "required"
                if allow_tools_this_round
                and tool_call_required
                and not tool_requirement_satisfied
                and supports_required_tool_choice(candidate.provider_type, candidate.model_name)
                else ("auto" if allow_tools_this_round else None)
            ),
        )
        provider_continuation: str | None = None
        try:
            if supports_live_steering:
                assert poll_messages is not None
                response, steered_messages, provider_continuation = (
                    await _stream_child_provider_turn(
                        provider,
                        request,
                        poll_messages=poll_messages,
                        cancel_check=context.cancel_check,
                    )
                )
                if steered_messages:
                    append_incoming_messages(steered_messages)
                    continue
                if response is None:
                    raise RuntimeError("The child provider stream ended without a response.")
            else:
                response = await asyncio.to_thread(provider.generate, request)
        except _ChildTurnCancelledError:
            return SubagentOutcome(
                text=answer,
                stop_reason="cancelled",
                diagnostic="The delegated child was cancelled.",
                rounds=rounds,
                tool_calls=len(called_tools),
                called_tools=called_tools,
            )
        except ProviderRequestError as exc:
            return SubagentOutcome(
                text=answer,
                stop_reason="error",
                diagnostic=f"The child's provider request failed: {exc}",
                rounds=rounds,
                tool_calls=len(called_tools),
                called_tools=called_tools,
            )
        except Exception as exc:  # noqa: BLE001
            logger.exception("DeepSpace subagent provider request failed")
            return SubagentOutcome(
                text=answer,
                stop_reason="error",
                diagnostic=f"The child's provider request failed: {exc}",
                rounds=rounds,
                tool_calls=len(called_tools),
                called_tools=called_tools,
            )
        if response is None:
            return SubagentOutcome(
                text=answer,
                stop_reason="error",
                diagnostic="The child's provider returned no response.",
                rounds=rounds,
                tool_calls=len(called_tools),
                called_tools=called_tools,
            )
        answer = response.content or ""
        raw_thinking = str(getattr(response, "thinking_content", None) or "").strip()
        redacted_thinking = redact_reasoning_text(raw_thinking).strip() if raw_thinking else ""
        if redacted_thinking:
            think_step_id = f"child_{child.id}_think_r{rounds}"
            bounded_thinking = redacted_thinking[:8000]
            _record_child_tool_event(
                context,
                child,
                event_type=SUBAGENT_THINKING,
                tool_name="",
                payload={
                    "step_id": think_step_id,
                    "round": rounds,
                    "text": bounded_thinking,
                },
            )
            _emit_child_activity(
                context,
                {
                    "event": "subagent_activity",
                    "kind": "thinking",
                    "subagent_id": str(child.id),
                    "label": child.label,
                    "mode": child.mode,
                    "round": rounds,
                    "step_id": think_step_id,
                    "text": bounded_thinking,
                    "status": "completed",
                    "timestamp": datetime.now(UTC).isoformat(),
                },
            )
        tool_calls = response.tool_calls or []
        if not tool_calls and answer:
            from app.deepspace.services.permissions.xml_tool_calls import extract_inline_tool_calls

            extracted = extract_inline_tool_calls(answer, call_id_prefix="subagent_xml_call")
            if extracted.tool_calls:
                tool_calls = extracted.tool_calls
                answer = extracted.cleaned_text
        if not tool_calls:
            if tool_call_required and not tool_requirement_satisfied:
                if tool_call_recovery_retries < 1:
                    tool_call_recovery_retries += 1
                    if answer:
                        messages.append({"role": "assistant", "content": answer})
                    messages.append(
                        {
                            "role": "user",
                            "content": (
                                "This delegated task requires an actual structured tool call. "
                                "Use the relevant tool from the supplied schemas now; do not "
                                "claim the check was done without a tool result."
                            ),
                        }
                    )
                    continue
                answer = "No live check was performed because the child model did not call a supplied tool."
                _record_turn_exchange(child, task="\n\n".join(task_parts), answer=answer)
                _emit_child_activity(
                    context,
                    {
                        "event": "subagent_activity",
                        "kind": "end",
                        "subagent_id": str(child.id),
                        "label": child.label,
                        "mode": child.mode,
                        "status": "failed",
                        "stop_reason": "error",
                        "rounds": rounds,
                        "tool_calls": len(called_tools),
                        "summary": answer[:1000],
                        "completed_at": datetime.now(UTC).isoformat(),
                    },
                )
                return SubagentOutcome(
                    text=answer[:MAX_RESULT_CHARS],
                    stop_reason="error",
                    diagnostic="No tool was called after one correction attempt.",
                    rounds=rounds,
                    tool_calls=len(called_tools),
                    called_tools=called_tools,
                )
            _record_turn_exchange(child, task="\n\n".join(task_parts), answer=answer)
            _emit_child_activity(
                context,
                {
                    "event": "subagent_activity",
                    "kind": "end",
                    "subagent_id": str(child.id),
                    "label": child.label,
                    "mode": child.mode,
                    "status": "completed",
                    "stop_reason": "completed",
                    "rounds": rounds,
                    "tool_calls": len(called_tools),
                    "summary": answer[:8000],
                    "completed_at": datetime.now(UTC).isoformat(),
                },
            )
            return SubagentOutcome(
                text=answer[:MAX_RESULT_CHARS],
                stop_reason="completed",
                rounds=rounds,
                tool_calls=len(called_tools),
                called_tools=called_tools,
            )
        if answer.strip():
            msg_step_id = f"child_{child.id}_msg_r{rounds}"
            bounded_msg = answer.strip()[:8000]
            _record_child_tool_event(
                context,
                child,
                event_type=SUBAGENT_MODEL_MESSAGE,
                tool_name="",
                payload={
                    "step_id": msg_step_id,
                    "round": rounds,
                    "text": bounded_msg,
                },
            )
            _emit_child_activity(
                context,
                {
                    "event": "subagent_activity",
                    "kind": "model_message",
                    "subagent_id": str(child.id),
                    "label": child.label,
                    "mode": child.mode,
                    "round": rounds,
                    "step_id": msg_step_id,
                    "text": bounded_msg,
                    "status": "completed",
                    "timestamp": datetime.now(UTC).isoformat(),
                },
            )
        assistant_message: dict[str, Any] = {
            "role": "assistant",
            "content": answer,
            "tool_calls": tool_calls,
        }
        if uses_deepseek_reasoning_protocol(candidate.provider_type, candidate.model_name) and (
            provider_continuation or raw_thinking
        ):
            assistant_message["reasoning_content"] = provider_continuation or raw_thinking
        messages.append(assistant_message)
        results_by_index: dict[int, dict[str, Any]] = {}
        valid_items: list[dict[str, Any]] = []
        round_max_repeats = 0
        for idx, call in enumerate(tool_calls):
            function = call.get("function") if isinstance(call, dict) else None
            if not isinstance(function, dict):
                continue
            name = str(function.get("name") or "")
            call_id = str(call.get("id") or f"call-{uuid.uuid4()}")
            if name not in names:
                results_by_index[idx] = {
                    "role": "tool",
                    "tool_call_id": call_id,
                    "content": f"The tool '{name}' is not available to this agent.",
                }
                continue
            arguments = _parse_arguments(function.get("arguments"))
            called_tools.append(name)
            call_signature = (
                f"{name}:{json.dumps(arguments, sort_keys=True, ensure_ascii=False, default=str)}"
            )
            repeat_count = repeated_call_counts.get(call_signature, 0) + 1
            repeated_call_counts[call_signature] = repeat_count
            round_max_repeats = max(round_max_repeats, repeat_count)
            if (
                name != MCP_BROKER_TOOL
                or not connected_service_tool_required
                or str(arguments.get("operation") or "") in {"call", "result"}
            ):
                tool_requirement_satisfied = True
            # The child's own tool calls are recorded in the typed log of
            # the conversation they belong to, so a child's trajectory is as
            # complete as its parent's.
            _record_child_tool_event(
                context,
                child,
                event_type=TOOL_CALL,
                tool_name=name,
                payload={"call_id": call_id, "arguments": _summarize_arguments(arguments)},
            )
            step_id = f"child_{child.id}_r{rounds}_{idx}"
            _emit_child_activity(
                context,
                {
                    "event": "subagent_activity",
                    "kind": "tool_start",
                    "subagent_id": str(child.id),
                    "label": child.label,
                    "mode": child.mode,
                    "round": rounds,
                    "step_id": step_id,
                    "tool_id": call_id,
                    "tool_name": name,
                    "tool_input": _summarize_arguments(arguments),
                    "started_at": datetime.now(UTC).isoformat(),
                },
            )
            valid_items.append(
                {
                    "index": idx,
                    "step_id": step_id,
                    "call_id": call_id,
                    "tool_name": name,
                    "arguments": arguments,
                }
            )

        def _is_child_call_parallel_safe(item: dict[str, Any]) -> bool:
            tool_name = str(item.get("tool_name") or "")
            args = item.get("arguments") or {}
            try:
                from app.deepspace.services.integrations.bridges.host_access import (
                    is_known_read_only_command,
                )
                from app.deepspace.services.tools import (
                    NATIVE_CONCURRENCY_SAFE_TOOLS,
                    NATIVE_TOOL_MODES,
                )

                mode = NATIVE_TOOL_MODES.get(tool_name)
                if mode is None:
                    return False
                if mode == "read" or tool_name in NATIVE_CONCURRENCY_SAFE_TOOLS:
                    return True
                if tool_name in {"bash", "pwsh"} and isinstance(args, dict):
                    return is_known_read_only_command(str(args.get("command") or ""))
            except Exception:  # noqa: BLE001
                return False
            return False

        async def _run_child_item(
            item: dict[str, Any],
            semaphore: asyncio.Semaphore | None,
            results_map: dict[int, dict[str, Any]] = results_by_index,
            round_num: int = rounds,
            child_id_str: str = str(child.id),
            child_label: str | None = child.label,
            child_mode: str = child.mode,
        ) -> None:
            name = str(item["tool_name"])
            call_id = str(item["call_id"])
            step_id = str(item.get("step_id") or call_id)
            arguments = item["arguments"]
            idx = int(item["index"])

            async def _invoke() -> Any:
                return await executor(name, arguments)

            started = time.monotonic()
            failure: str | None = None
            try:
                if semaphore is not None:
                    async with semaphore:
                        result = await _invoke()
                else:
                    result = await _invoke()
            except Exception as exc:  # noqa: BLE001
                failure = f"The tool '{name}' failed: {exc}"
                result = {"status": "error", "message": failure}
            duration_ms = int((time.monotonic() - started) * 1000)
            serialized_content = _tool_result_content(result)
            _record_child_tool_event(
                context,
                child,
                event_type=TOOL_RESULT,
                tool_name=name,
                payload=(
                    {
                        "call_id": call_id,
                        "status": "failed",
                        "error": failure,
                        "duration_ms": duration_ms,
                        "output_preview": serialized_content[:2000],
                    }
                    if failure is not None
                    else {
                        "call_id": call_id,
                        "status": "completed",
                        "duration_ms": duration_ms,
                        "output_preview": serialized_content[:2000],
                    }
                ),
            )
            if context.progress_callback is not None:
                with contextlib.suppress(Exception):
                    status_label = "failed" if failure is not None else "done"
                    context.progress_callback(
                        f"Round {round_num}: {name} ({status_label}, {duration_ms}ms)"
                    )
            _emit_child_activity(
                context,
                {
                    "event": "subagent_activity",
                    "kind": "tool_result",
                    "subagent_id": child_id_str,
                    "label": child_label,
                    "mode": child_mode,
                    "round": round_num,
                    "step_id": step_id,
                    "tool_id": call_id,
                    "tool_name": name,
                    "status": "failed" if failure is not None else "completed",
                    "duration_ms": duration_ms,
                    "error": failure,
                    "output_preview": serialized_content[:1500],
                    "completed_at": datetime.now(UTC).isoformat(),
                },
            )
            results_map[idx] = {
                "role": "tool",
                "tool_call_id": call_id,
                "content": serialized_content,
            }

        max_parallel = max(
            1,
            min(
                int(
                    getattr(getattr(context, "settings", None), "deepspace_max_concurrent_tools", 8)
                ),
                32,
            ),
        )
        read_semaphore = asyncio.Semaphore(max_parallel)
        for batch in plan_execution_batches(valid_items, is_read=_is_child_call_parallel_safe):
            if batch.parallel and len(batch.calls) > 1:
                if context.progress_callback is not None:
                    with contextlib.suppress(Exception):
                        batch_names = ", ".join(str(item["tool_name"]) for item in batch.calls)
                        context.progress_callback(
                            f"Round {rounds}: running {batch_names} in parallel"
                        )
                await asyncio.gather(
                    *(_run_child_item(item, read_semaphore) for item in batch.calls)
                )
            else:
                if context.progress_callback is not None:
                    with contextlib.suppress(Exception):
                        context.progress_callback(
                            f"Round {rounds}: running {batch.calls[0]['tool_name']}"
                        )
                await _run_child_item(batch.calls[0], None)

        for idx in sorted(results_by_index):
            messages.append(results_by_index[idx])

        if round_max_repeats >= FORCE_SUMMARY_CHILD_TOOL_REPEATS:
            force_final_summary = True
            messages.append(
                {
                    "role": "user",
                    "content": (
                        "Anti-loop guard: identical tool calls were repeated without progress. "
                        "Do not call more tools. Summarize everything completed and verified now."
                    ),
                }
            )
        elif round_max_repeats >= MAX_IDENTICAL_CHILD_TOOL_REPEATS:
            messages.append(
                {
                    "role": "user",
                    "content": (
                        "Notice: an identical tool call was repeated multiple times. Switch strategy, "
                        "inspect already-gathered outputs, or return your verified final answer."
                    ),
                }
            )
        if effective_max_rounds > 1 and rounds == effective_max_rounds - 1:
            messages.append(
                {
                    "role": "user",
                    "content": (
                        "Final round budget notice: do not start new work. Deliver a complete summary "
                        "of everything completed, exact file paths/evidence produced, and any remaining "
                        "steps so the parent or a follow-up turn can continue seamlessly."
                    ),
                }
            )

    if answer.strip():
        _record_turn_exchange(child, task="\n\n".join(task_parts), answer=answer[:MAX_RESULT_CHARS])
    _emit_child_activity(
        context,
        {
            "event": "subagent_activity",
            "kind": "end",
            "subagent_id": str(child.id),
            "label": child.label,
            "mode": child.mode,
            "status": "failed",
            "stop_reason": "max_rounds",
            "rounds": rounds,
            "tool_calls": len(called_tools),
            "summary": answer[:1000],
            "completed_at": datetime.now(UTC).isoformat(),
        },
    )
    return SubagentOutcome(
        text=answer[:MAX_RESULT_CHARS],
        stop_reason="max_rounds",
        diagnostic=f"The child used its {effective_max_rounds} round budget without answering.",
        rounds=rounds,
        tool_calls=len(called_tools),
        called_tools=called_tools,
    )


def child_reported_status(child: DeepSpaceSubagentRun) -> str:
    """Return the status the product reports for one child.

    A child whose last turn completed is finished, whatever the work state
    its record carries, so the product reports ``completed`` for it.  A child
    that is working reports ``running``, and a child whose turn ended in a
    failure reports that reason.

    Args:
        child: The durable child record.

    Returns:
        The status the product reports.
    """
    if (
        getattr(child, "status", None) == CHILD_STATUS_IDLE
        and getattr(child, "stop_reason", None) == CHILD_STATUS_COMPLETED
    ):
        return CHILD_STATUS_COMPLETED
    return str(getattr(child, "status", None) or CHILD_STATUS_IDLE)


def _record_child_tool_event(
    context: ToolContext,
    child: DeepSpaceSubagentRun,
    *,
    event_type: str,
    tool_name: str,
    payload: dict[str, Any],
) -> None:
    """Append one event for a child's own tool call to the typed log.

    The typed log records every tool call, whatever the outcome, so a
    child's trajectory is as complete as its parent's.  A failure to append
    must never fail the child's turn, so a storage problem is reported and
    the turn continues.

    Args:
        context: The calling request's tool context.
        child: The durable child record.
        event_type: The event name.
        tool_name: The tool the event concerns.
        payload: The event's data.
    """
    db = context.db
    if db is None:
        return
    try:
        SessionEventStore(db).append(
            tenant_id=context.auth.tenant_id,
            user_id=context.auth.user_id,
            conversation_id=context.conversation_id,
            event_type=event_type,
            payload=payload,
            run_id=context.run_id,
            subagent_id=child.id,
            turn=child.delegation_depth,
            tool_name=tool_name,
        )
        db.commit()
    except Exception:  # noqa: BLE001
        try:
            db.rollback()
        except Exception:  # noqa: BLE001
            logger.warning("DeepSpace child tool event rollback failed", exc_info=True)
        logger.warning("DeepSpace child tool event append failed", exc_info=True)


def _summarize_arguments(arguments: dict[str, Any]) -> dict[str, Any]:
    """Reduce a tool call's arguments to a short, storable summary.

    Args:
        arguments: The validated tool arguments.

    Returns:
        The shortened arguments.
    """
    from app.deepspace.services.chat_service import summarize_tool_arguments

    return summarize_tool_arguments(arguments)


def new_child_record(
    *,
    tenant_id: uuid.UUID,
    user_id: uuid.UUID,
    conversation_id: uuid.UUID,
    parent_run_id: uuid.UUID | None,
    parent_agent_id: uuid.UUID | None,
    origin: str,
    mode: str,
    label: str,
    delegation_depth: int,
    agent_provider: str | None,
    agent_model: str | None,
    reasoning_effort: str | None,
    persona: str | None,
    tool_filter: dict[str, list[str]],
    inherited_history: list[dict[str, Any]] | None = None,
    status: str = CHILD_STATUS_RUNNING,
) -> DeepSpaceSubagentRun:
    """Build the durable record for a new child.

    The record is what the subagent worker picks a child up from, so it
    carries the parent's link, the child's depth below the root agent, the
    composition the child runs under, and the status that says whether the
    child is working.

    Args:
        tenant_id: The owning tenant.
        user_id: The owning user.
        conversation_id: The conversation the child belongs to.
        parent_run_id: The run that started the child.
        parent_agent_id: The immediate parent child.
        origin: ``subagent`` or ``fork``.
        mode: ``one-shot`` or ``continuable``.
        label: The short description of the delegation.
        delegation_depth: The child's depth below the root agent.
        agent_provider: The provider route the child runs under.
        agent_model: The model the child runs under.
        reasoning_effort: The reasoning effort the child runs under.
        persona: The per-child persona.
        tool_filter: The tool restriction for the child.
        inherited_history: The history prefix a forked child starts from.
        status: The status the child starts in.

    Returns:
        The unsaved child record.
    """
    child = DeepSpaceSubagentRun(
        id=generate_uuid7_with_fallback(),
        tenant_id=tenant_id,
        user_id=user_id,
        conversation_id=conversation_id,
        parent_run_id=parent_run_id,
        parent_agent_id=parent_agent_id,
        origin=origin,
        mode=mode,
        label=label[:255],
        delegation_depth=delegation_depth,
        agent_provider=agent_provider,
        agent_model=agent_model,
        reasoning_effort=reasoning_effort,
        persona=persona,
        tool_filter=dict(tool_filter),
        inherited_history=list(inherited_history or []),
        status=status,
    )
    child.descriptor = build_child_descriptor(child)
    return child
