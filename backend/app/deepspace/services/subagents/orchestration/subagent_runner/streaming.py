from __future__ import annotations

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from app.deepspace.services.tools._base import ToolContext


from .shared import (
    CHILD_SYSTEM_PROMPT,
    STEERING_POLL_INTERVAL_SECONDS,
    Any,
    Awaitable,
    Callable,
    ChatGenerateRequest,
    ChatGenerateResponse,
    DeepSpaceSubagentRun,
    asyncio,
    cast,
    contextlib,
    json,
    redact_reasoning_text,
    tool_filter_for_child,
)  # noqa: F401  # noqa: F401


class _ChildTurnCancelledError(Exception):
    """The durable child was interrupted while its provider stream was open."""


def _accumulate_streamed_tool_calls(accumulator: dict[int, dict[str, Any]], deltas: object) -> None:
    """Join provider tool-call fragments into the response shape used by the loop."""
    if isinstance(deltas, dict):
        deltas = [deltas]
    if not isinstance(deltas, list):
        return
    for position, item in enumerate(deltas):
        if not isinstance(item, dict):
            continue
        try:
            index = int(item.get("index", position))
        except (TypeError, ValueError):
            index = position
        call = accumulator.setdefault(
            index,
            {
                "id": f"tool_{index}",
                "type": "function",
                "function": {"name": "", "arguments": ""},
            },
        )
        call_id = item.get("id")
        if isinstance(call_id, str) and call_id.strip():
            call["id"] = call_id.strip()
        function = item.get("function") if isinstance(item.get("function"), dict) else item
        name = function.get("name") if isinstance(function, dict) else None
        if isinstance(name, str) and name.strip():
            call["function"]["name"] = name.strip()
        arguments = function.get("arguments") if isinstance(function, dict) else None
        if isinstance(arguments, dict):
            arguments = json.dumps(arguments, ensure_ascii=False)
        if isinstance(arguments, str):
            call["function"]["arguments"] += arguments
        thought_signature = item.get("thought_signature") or item.get("thoughtSignature")
        if isinstance(thought_signature, str) and thought_signature.strip():
            call["thought_signature"] = thought_signature.strip()


async def _close_provider_stream(iterator: Any, pending: asyncio.Task[Any]) -> None:
    """Cancel the current provider read and close its async stream promptly."""
    if not pending.done():
        pending.cancel()
    await asyncio.gather(pending, return_exceptions=True)
    close = getattr(iterator, "aclose", None)
    if callable(close):
        with contextlib.suppress(Exception):
            await close()


async def _stream_child_provider_turn(
    provider: Any,
    request: ChatGenerateRequest,
    *,
    poll_messages: Callable[[], Awaitable[list[dict[str, Any]]]],
    cancel_check: Callable[[], bool] | None,
) -> tuple[ChatGenerateResponse | None, list[dict[str, Any]], str | None]:
    """Stream one child response, aborting it when new durable input arrives.

    Cancelling the ``anext`` task closes the provider's asynchronous transport,
    so the stale response cannot later trigger a tool call. The caller appends
    the newly claimed inbox messages and starts a fresh provider request.
    """
    stream_factory = getattr(provider, "stream_generate_events", None)
    if not callable(stream_factory):
        response = await asyncio.to_thread(provider.generate, request)
        return response, [], None

    from app.deepspace.services.permissions.xml_tool_calls import XmlToolCallStreamBuffer

    iterator = aiter(stream_factory(request))
    pending = asyncio.create_task(anext(iterator))
    text_parts: list[str] = []
    thinking_parts: list[str] = []
    continuation_parts: list[str] = []
    tool_calls: dict[int, dict[str, Any]] = {}
    xml_tool_buffer = XmlToolCallStreamBuffer()
    try:
        while True:
            done, _ = await asyncio.wait({pending}, timeout=STEERING_POLL_INTERVAL_SECONDS)
            if not done:
                if cancel_check is not None and cancel_check():
                    await _close_provider_stream(iterator, pending)
                    raise _ChildTurnCancelledError
                incoming = await poll_messages()
                if incoming:
                    await _close_provider_stream(iterator, pending)
                    return None, incoming, None
                continue

            try:
                event = pending.result()
            except StopAsyncIteration:
                incoming = await poll_messages()
                if incoming:
                    return None, incoming, None
                trailing, extracted = xml_tool_buffer.finalize(
                    start_index=(max(tool_calls.keys(), default=-1) + 1),
                    call_id_prefix="subagent_xml_call",
                )
                merged_calls = [tool_calls[index] for index in sorted(tool_calls)]
                if extracted.tool_calls:
                    merged_calls.extend(extracted.tool_calls)
                    final_content = extracted.cleaned_text
                else:
                    if trailing:
                        text_parts.append(trailing)
                    final_content = "".join(text_parts)
                return (
                    ChatGenerateResponse(
                        content=final_content,
                        thinking_content="".join(thinking_parts) or None,
                        tool_calls=merged_calls or None,
                    ),
                    [],
                    "".join(continuation_parts) or None,
                )

            if isinstance(event, str):
                safe = xml_tool_buffer.feed(event)
                if safe:
                    text_parts.append(safe)
            elif isinstance(event, dict):
                event_type = str(event.get("type") or "")
                if event_type == "provider_continuation":
                    continuation_val = event.get("reasoning_content")
                    if isinstance(continuation_val, str) and continuation_val:
                        continuation_parts.append(continuation_val)
                elif event_type in {"thinking", "reasoning", "reasoning_delta"}:
                    reasoning_val = event.get("text") or event.get("content")
                    if isinstance(reasoning_val, str) and reasoning_val:
                        thinking_parts.append(redact_reasoning_text(reasoning_val))
                else:
                    provider_reasoning = (
                        event.get("reasoning_content")
                        or event.get("reasoning")
                        or event.get("thinking")
                    )
                    if isinstance(provider_reasoning, str) and provider_reasoning:
                        thinking_parts.append(redact_reasoning_text(provider_reasoning))
                    if event_type in {"delta", "text", "content"}:
                        value = event.get("text") or event.get("content")
                        if isinstance(value, str):
                            safe = xml_tool_buffer.feed(value)
                            if safe:
                                text_parts.append(safe)
                    elif event_type in {
                        "tool_calls_delta",
                        "tool_call_delta",
                        "tool_call",
                        "tool_calls",
                        "function_call",
                    }:
                        _accumulate_streamed_tool_calls(
                            tool_calls,
                            event.get("tool_calls")
                            or event.get("tool_call")
                            or event.get("function_call"),
                        )
            pending = asyncio.create_task(anext(iterator))
    finally:
        if not pending.done():
            await _close_provider_stream(iterator, pending)


def build_child_descriptor(
    child: DeepSpaceSubagentRun,
) -> dict[str, Any]:
    """Build the versioned descriptor that makes a child resumable.

    The descriptor stores the composition a later turn needs to rebuild the
    same child: its provider, model, reasoning effort, persona, tool
    restriction, and skill visibility scope.

    Args:
        child: The durable child record.

    Returns:
        The descriptor payload.
    """
    from app.deepspace.services.subagents.orchestration.subagent_descriptor import (
        snapshot_subagent_descriptor,
    )

    return snapshot_subagent_descriptor(
        mode=child.mode,  # type: ignore[arg-type]
        provider="deepspace",
        label=child.label or "",
        agent_provider=child.agent_provider,
        agent_model=child.agent_model,
        agent_reasoning_effort=child.reasoning_effort,
        persona=child.persona,
        tool_filter=tool_filter_for_child(child) or None,
        agent_preset=(
            str(child.descriptor.get("agentPreset"))
            if isinstance(child.descriptor, dict) and child.descriptor.get("agentPreset")
            else None
        ),
        skill_scope=(
            cast(dict[str, Any], child.descriptor["skillScope"])
            if isinstance(child.descriptor, dict)
            and isinstance(child.descriptor.get("skillScope"), dict)
            else None
        ),
    )


def _system_messages(child: DeepSpaceSubagentRun) -> list[dict[str, Any]]:
    """Build the child's base system messages.

    Args:
        child: The durable child record.

    Returns:
        The system messages that precede the child's task.
    """
    messages: list[dict[str, Any]] = [{"role": "system", "content": CHILD_SYSTEM_PROMPT}]
    if child.persona:
        messages.append({"role": "system", "content": child.persona})
    return messages


async def _child_system_messages(
    context: ToolContext,
    child: DeepSpaceSubagentRun,
) -> list[dict[str, Any]]:
    """Build the child's system messages, including its visible skills.

    A child resolves the same workspace registry as its parent, so without a
    scope-filtered catalog it would either not know about the skills it was
    granted or be told about skills it is not allowed to load.

    Args:
        context: The child's own tool context, carrying its skill scope.
        child: The durable child record.

    Returns:
        The system messages that precede the child's task.
    """
    from app.deepspace.services.workspace.core.workspace_instructions import (
        prepare_skill_catalog_message,
    )

    messages = _system_messages(child)
    catalog = prepare_skill_catalog_message(
        context.settings,
        context.auth,
        scope=getattr(context, "skill_scope", None),
        workspace_root=context.workspace_root,
    )
    if catalog is not None:
        messages.append({"role": "system", "content": str(catalog.get("content") or "")})
    return messages


def _tool_result_content(payload: Any) -> str:
    """Render one tool result as the text a provider expects.

    Args:
        payload: The tool's JSON-serializable result.

    Returns:
        The rendered content.
    """
    try:
        return json.dumps(payload, ensure_ascii=False, default=str)
    except (TypeError, ValueError):
        return str(payload)


def _parse_arguments(raw: Any) -> dict[str, Any]:
    """Parse a tool call's arguments.

    Args:
        raw: The raw argument string from the provider.

    Returns:
        The parsed arguments, or an empty mapping when they do not parse.
    """
    if isinstance(raw, dict):
        return raw
    if not isinstance(raw, str) or not raw.strip():
        return {}
    try:
        parsed = json.loads(raw)
    except (TypeError, ValueError):
        return {}
    return parsed if isinstance(parsed, dict) else {}


def _candidate_supports_tool_calls(context: ToolContext, candidate: Any) -> bool:
    """Read known model tool capability without probing or changing providers."""
    if str(getattr(candidate, "provider_type", "")).casefold() == "manus":
        return False
    selection_service = context.provider_selection
    model_cache = getattr(selection_service, "model_cache", None)
    provider_config_id = getattr(candidate, "provider_config_id", None)
    if model_cache is not None and provider_config_id is not None:
        try:
            cached = model_cache.get_model(
                tenant_id=context.auth.tenant_id,
                provider_config_id=provider_config_id,
                model_name=candidate.model_name,
                model_kind="chat",
            )
        except Exception:  # noqa: BLE001 - stale capability metadata must not break delegation.
            cached = None
        capabilities = getattr(cached, "capabilities_json", None)
        if isinstance(capabilities, dict):
            for key in ("supports_tools", "supports_tool_use", "tool_use"):
                value = capabilities.get(key)
                if isinstance(value, bool):
                    return value
    return True


def resolve_child_candidate(
    context: ToolContext,
    child: DeepSpaceSubagentRun,
    *,
    requires_tools: bool = False,
) -> Any:
    """Resolve the provider route a child runs under.

    A child that named its own provider and model uses the first candidate
    that matches; otherwise it inherits the conversation's selected model.

    Args:
        context: The calling request's tool context.
        child: The durable child record.

    Returns:
        The selected provider candidate.

    Raises:
        RuntimeError: When no chat model is configured.
    """
    selection_service = context.provider_selection
    if selection_service is None:
        raise RuntimeError("No provider selection service is available for the child agent.")
    selection = selection_service.resolve_chat(
        tenant_id=context.auth.tenant_id,
        workspace_id=None,
        actor_user_id=context.auth.user_id,
        allow_live_model_discovery=False,
    )
    candidates = list(selection.candidates)
    if not candidates:
        raise RuntimeError("No DeepSpace chat model is configured for the child agent.")
    selected = None
    if child.agent_provider and child.agent_model:
        for candidate in candidates:
            if (
                candidate.provider_type == child.agent_provider
                and candidate.model_name == child.agent_model
            ):
                selected = candidate
                break
    if selected is None:
        selected = candidates[0]
    if not requires_tools or _candidate_supports_tool_calls(context, selected):
        return selected
    if child.agent_provider and child.agent_model:
        raise RuntimeError(
            "The child agent's selected model does not support structured tool calls."
        )
    capable = next(
        (
            candidate
            for candidate in candidates
            if _candidate_supports_tool_calls(context, candidate)
        ),
        None,
    )
    if capable is None:
        raise RuntimeError("No configured child model supports structured tool calls.")
    return capable
