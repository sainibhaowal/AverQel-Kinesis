from __future__ import annotations

from .messaging import (
    _pending_messages,
    _store_pending_messages,
)  # noqa: F401
from .shared import (
    CHILD_STATUS_COMPLETED,
    DELEGATION_PROGRESS_EVENT_TYPES,
    SUBAGENT_DESCRIPTOR,
    SUBAGENT_PRESET,
    SUBAGENT_RESULT,
    SUBAGENT_SPAWN,
    Any,
    DeepSpaceSessionEvent,
    DeepSpaceSubagentRun,
    LifecycleResult,
    ProviderResult,
    SubagentRunSpec,
    ToolContext,
    _activation_observer,
    _agent_snapshot,
    _child_count,
    _delegation_skill_scope,
    _inherited_history,
    _load_child,
    _max_children,
    _max_depth,
    _record_delegation_event,
    _record_skill_scope,
    asyncio,
    build_child_descriptor,
    child_reported_status,
    func,
    get_provider,
    logger,
    new_child_record,
    require_db,
    select,
    time,
    uuid,
)  # noqa: F401  # noqa: F401


async def _start_child(
    *,
    context: ToolContext,
    arguments: dict[str, Any],
    origin: str,
    mode: str,
    inherited_history: list[dict[str, Any]] | None,
) -> dict[str, Any]:
    """Start one child agent and run its first turn."""
    depth = context.depth + 1
    max_depth = _max_depth(context)
    if depth > max_depth:
        return {
            "status": "denied",
            "message": (
                f"This deployment allows {max_depth} level(s) of delegation, and this call "
                f"would start level {depth}."
            ),
            "max_depth": max_depth,
        }
    if _child_count(context) >= _max_children(context):
        return {
            "status": "denied",
            "message": (
                f"This conversation already holds the maximum of {_max_children(context)} "
                "child agents."
            ),
        }

    # Get backend selection
    backend_name = str(
        arguments.get("backend")
        or getattr(context.settings, "deepspace_subagent_default_backend", "in-process")
        or "in-process"
    )
    backend_config = arguments.get("backend_config") or {}

    if backend_name not in {
        "in-process",
        "in-process-inline",
        "acp",
        "claude-code",
        "codex",
        "dsh-sdk",
        "kinesis-sdk",
    }:
        return {
            "status": "denied",
            "message": f"Subagent backend '{backend_name}' is not supported by DeepSpace.",
        }
    if backend_name not in {"in-process", "in-process-inline"} and mode != "one-shot":
        return {
            "status": "denied",
            "message": (
                "External subagent backends currently support one-shot runs only. "
                "Use mode='one-shot' or the in-process backend for continuable children."
            ),
        }

    explicit_agent_preset = str(arguments.get("agent_preset") or "").strip() or None
    agent_preset = explicit_agent_preset or getattr(context, "agent_preset_override", None)
    if explicit_agent_preset:
        from app.deepspace.services.plugins.presets import PresetNotFoundError, get_preset

        try:
            agent_preset = get_preset(explicit_agent_preset).id
        except PresetNotFoundError as exc:
            return {"status": "denied", "message": str(exc)}

    if agent_preset and backend_name != "in-process":
        return {
            "status": "denied",
            "message": (
                "This external backend cannot enforce DeepSpace child agent presets. "
                "Use the in-process backend for preset-scoped children."
            ),
        }

    tool_filter = {
        "allow": [str(name) for name in (arguments.get("tool_allow") or [])],
        "deny": [str(name) for name in (arguments.get("tool_deny") or [])],
    }
    if backend_name not in {"in-process", "in-process-inline"} and (
        tool_filter["allow"] or tool_filter["deny"]
    ):
        return {
            "status": "denied",
            "message": (
                "This external backend cannot enforce DeepSpace per-child tool filters. "
                "Use the in-process backend to apply tool_allow/tool_deny safely."
            ),
        }
    if backend_name not in {"in-process", "in-process-inline"} and (
        arguments.get("skill_allow") is not None or arguments.get("skill_deny")
    ):
        return {
            "status": "denied",
            "message": (
                "This external backend cannot enforce DeepSpace per-child skill filters. "
                "Use the in-process backend to apply skill_allow/skill_deny safely."
            ),
        }

    # For in-process backend, create a durable child and dispatch its first
    # turn to the background worker rather than waiting for the child model.
    if backend_name == "in-process":
        from app.deepspace.services.subagents.orchestration.durable_subagent_manager import (
            get_durable_subagent_manager,
        )

        child = new_child_record(
            tenant_id=context.auth.tenant_id,
            user_id=context.auth.user_id,
            conversation_id=context.conversation_id,
            parent_run_id=context.run_id,
            parent_agent_id=context.parent_agent_id,
            origin=origin,
            mode=mode,
            label=str(arguments["description"]),
            delegation_depth=depth,
            agent_provider=arguments.get("provider"),
            agent_model=arguments.get("model"),
            reasoning_effort=(
                arguments.get("reasoning_effort")
                or getattr(context, "reasoning_effort", None)
                or ("auto" if getattr(context, "thinking_enabled", False) else None)
            ),
            persona=arguments.get("persona"),
            tool_filter=tool_filter,
            inherited_history=inherited_history,
        )
        child.status = "queued"
        if agent_preset:
            child.descriptor = {**dict(child.descriptor or {}), "agentPreset": agent_preset}
        _record_skill_scope(
            child,
            _delegation_skill_scope(context, child_id=child.id, arguments=arguments),
        )
        if not get_durable_subagent_manager().admit(
            require_db(context),
            child,
            max_children=_max_children(context),
        ):
            return {
                "status": "denied",
                "message": "The child could not be admitted within this conversation's ownership and child limit.",
            }
        queued_messages = _pending_messages(context, child)
        queued_messages.append({"id": str(uuid.uuid4()), "message": str(arguments["task"])})
        _store_pending_messages(context, child, queued_messages)
        require_db(context).commit()
        _record_delegation_event(
            context,
            event_type=SUBAGENT_SPAWN,
            child=child,
            payload={
                "mode": child.mode,
                "origin": child.origin,
                "depth": child.delegation_depth,
                "label": child.label,
            },
        )
        if explicit_agent_preset and agent_preset:
            _record_delegation_event(
                context,
                event_type=SUBAGENT_PRESET,
                child=child,
                payload={"agentPreset": agent_preset},
            )
        _record_delegation_event(
            context,
            event_type=SUBAGENT_DESCRIPTOR,
            child=child,
            payload=dict(build_child_descriptor(child)),
        )
        dispatched = _del_facade()._dispatch_child_turn(
            context,
            child=child,
        )
        return {
            "status": "queued",
            "agent_id": str(child.id),
            "mode": child.mode,
            "origin": child.origin,
            "depth": child.delegation_depth,
            "label": child.label,
            "task_queued": True,
            "dispatched": dispatched,
            "message": (
                "The child task is queued for background execution. "
                + (
                    "The background runtime accepted it; read the result with get_agent."
                    if dispatched
                    else "It remains saved in the child queue because the background runtime did not accept it."
                )
            ),
        }

    # For in-process-inline backend, run the child turn directly in this
    # process and return the answer immediately. No Celery worker handoff.
    # Existing Celery workers and the durable background path are untouched.
    if backend_name == "in-process-inline":
        from app.deepspace.services.subagents.orchestration.durable_subagent_manager import (
            get_durable_subagent_manager,
        )
        from app.deepspace.services.subagents.orchestration.subagent_runner import run_child_turn

        child = new_child_record(
            tenant_id=context.auth.tenant_id,
            user_id=context.auth.user_id,
            conversation_id=context.conversation_id,
            parent_run_id=context.run_id,
            parent_agent_id=context.parent_agent_id,
            origin=origin,
            mode=mode,
            label=str(arguments["description"]),
            delegation_depth=depth,
            agent_provider=arguments.get("provider"),
            agent_model=arguments.get("model"),
            reasoning_effort=(
                arguments.get("reasoning_effort")
                or getattr(context, "reasoning_effort", None)
                or ("auto" if getattr(context, "thinking_enabled", False) else None)
            ),
            persona=arguments.get("persona"),
            tool_filter=tool_filter,
            inherited_history=inherited_history,
        )
        child.status = "running"
        if agent_preset:
            child.descriptor = {**dict(child.descriptor or {}), "agentPreset": agent_preset}
        _record_skill_scope(
            child,
            _delegation_skill_scope(context, child_id=child.id, arguments=arguments),
        )
        if not get_durable_subagent_manager().admit(
            require_db(context),
            child,
            max_children=_max_children(context),
        ):
            return {
                "status": "denied",
                "message": "The child could not be admitted within this conversation's ownership and child limit.",
            }
        queued_messages = _pending_messages(context, child)
        queued_messages.append({"id": str(uuid.uuid4()), "message": str(arguments["task"])})
        _store_pending_messages(context, child, queued_messages)
        require_db(context).commit()
        _record_delegation_event(
            context,
            event_type=SUBAGENT_SPAWN,
            child=child,
            payload={
                "mode": child.mode,
                "origin": child.origin,
                "depth": child.delegation_depth,
                "label": child.label,
                "backend": backend_name,
            },
        )
        if explicit_agent_preset and agent_preset:
            _record_delegation_event(
                context,
                event_type=SUBAGENT_PRESET,
                child=child,
                payload={"agentPreset": agent_preset},
            )
        _record_delegation_event(
            context,
            event_type=SUBAGENT_DESCRIPTOR,
            child=child,
            payload=dict(build_child_descriptor(child)),
        )

        try:
            outcome = await run_child_turn(
                context=context,
                child=child,
                task=str(arguments["task"]),
                inherited_history=inherited_history,
            )
        except Exception as exc:  # noqa: BLE001
            logger.exception("DeepSpace inline subagent turn failed")
            child.status = "failed"
            child.stop_reason = "error"
            child.last_error = str(exc)
            require_db(context).commit()
            return {
                "status": "failed",
                "agent_id": str(child.id),
                "mode": child.mode,
                "origin": child.origin,
                "depth": child.delegation_depth,
                "label": child.label,
                "answer": "",
                "stop_reason": "error",
                "diagnostic": str(exc),
                "rounds": 0,
                "tools_used": [],
                "backend": backend_name,
            }

        child.result_text = outcome.text
        child.stop_reason = outcome.stop_reason
        child.status = "completed" if outcome.stop_reason == "completed" else "idle"
        child.last_error = outcome.diagnostic
        require_db(context).commit()

        _record_delegation_event(
            context,
            event_type=SUBAGENT_RESULT,
            child=child,
            payload={
                "stop_reason": outcome.stop_reason,
                "rounds": outcome.rounds,
                "tools_used": outcome.called_tools,
                "backend": backend_name,
            },
        )

        return {
            "status": "ok" if outcome.stop_reason == "completed" else "failed",
            "agent_id": str(child.id),
            "mode": child.mode,
            "origin": child.origin,
            "depth": child.delegation_depth,
            "label": child.label,
            "answer": outcome.text,
            "stop_reason": outcome.stop_reason,
            "diagnostic": outcome.diagnostic,
            "rounds": outcome.rounds,
            "tools_used": outcome.called_tools,
            "backend": backend_name,
        }

    # For out-of-process backends, use provider
    provider = get_provider(backend_name)
    if provider is None:
        return {
            "status": "error",
            "message": f"Subagent backend '{backend_name}' is not configured.",
        }

    # Create a child record for tracking
    child = new_child_record(
        tenant_id=context.auth.tenant_id,
        user_id=context.auth.user_id,
        conversation_id=context.conversation_id,
        parent_run_id=context.run_id,
        parent_agent_id=context.parent_agent_id,
        origin=origin,
        mode=mode,
        label=str(arguments["description"]),
        delegation_depth=depth,
        agent_provider=backend_name,
        agent_model=arguments.get("model"),
        reasoning_effort=(
            arguments.get("reasoning_effort")
            or getattr(context, "reasoning_effort", None)
            or ("auto" if getattr(context, "thinking_enabled", False) else None)
        ),
        persona=arguments.get("persona"),
        tool_filter=tool_filter,
        inherited_history=inherited_history,
    )
    if agent_preset:
        child.descriptor = {**dict(child.descriptor or {}), "agentPreset": agent_preset}
    from app.deepspace.services.subagents.orchestration.durable_subagent_manager import (
        get_durable_subagent_manager,
    )

    if not get_durable_subagent_manager().admit(
        require_db(context),
        child,
        max_children=_max_children(context),
    ):
        return {
            "status": "denied",
            "message": "The child could not be admitted within this conversation's ownership and child limit.",
        }

    _record_delegation_event(
        context,
        event_type=SUBAGENT_SPAWN,
        child=child,
        payload={
            "mode": child.mode,
            "origin": child.origin,
            "depth": child.delegation_depth,
            "label": child.label,
            "backend": backend_name,
        },
    )
    if explicit_agent_preset and agent_preset:
        _record_delegation_event(
            context,
            event_type=SUBAGENT_PRESET,
            child=child,
            payload={"agentPreset": agent_preset},
        )
    _record_delegation_event(
        context,
        event_type=SUBAGENT_DESCRIPTOR,
        child=child,
        payload=dict(child.descriptor or build_child_descriptor(child)),
    )

    # Build run spec for out-of-process provider
    resolved_cwd = backend_config.get("cwd") or (
        context.workspace_root.as_posix() if context.workspace_root else "."
    )
    if arguments.get("workspace") == "worktree" and context.workspace_root is not None:
        try:
            from app.deepspace.services.workspace.core.worktree import create_worktree

            wt = create_worktree(
                context.workspace_root,
                name=f"subagent-{str(child.id)[:8]}",
                settings=context.settings,
            )
            resolved_cwd = wt.directory
            child.descriptor = {
                **dict(child.descriptor or {}),
                "worktreeDirectory": wt.directory,
                "worktreeBranch": wt.branch,
            }
        except Exception as exc:  # noqa: BLE001
            logger.warning("Failed to create subagent git worktree: %s", exc)

    run_spec = SubagentRunSpec(
        task=str(arguments["task"]),
        persona=arguments.get("persona"),
        # The KineSis SDK runtime owns its route; DeepSpace provider ids are not KineSis
        # provider ids. Its provider/model are set by the operator config.
        model=None if backend_name == "kinesis-sdk" else arguments.get("model"),
        provider=None if backend_name == "kinesis-sdk" else arguments.get("provider"),
        tool_allow=arguments.get("tool_allow"),
        tool_deny=arguments.get("tool_deny"),
        cwd=resolved_cwd,
        env=backend_config.get("env") or {},
        depth=depth,
        parent_run_id=context.run_id,
        conversation_id=context.conversation_id,
        tenant_id=context.auth.tenant_id,
        user_id=context.auth.user_id,
    )

    # Start/end observations bracket the actual external process activation,
    # not merely the durable child-row admission above.
    activation_id = str(uuid.uuid4())
    observer = _activation_observer(
        context,
        child,
        provider=backend_name,
        run_id=activation_id,
    )
    observer.start()
    cancel_check = context.cancel_check or (lambda: False)
    try:
        result = await provider.run(run_spec, cancel_check)
    except Exception as exc:  # noqa: BLE001 - keep the durable run and event trail coherent
        logger.warning("DeepSpace external subagent provider failed", exc_info=True)
        result = ProviderResult(status="failed", answer="", error=str(exc))

    # Update child record
    child.result_text = result.answer
    child.stop_reason = result.status
    child.turn_count = 1
    child.status = "idle" if result.status == "completed" else result.status
    child.last_error = result.error
    child.descriptor = build_child_descriptor(child)
    require_db(context).commit()

    observer.settle(
        LifecycleResult(
            output=[result.answer] if result.answer else [],
            stop_reason=str(getattr(result, "stop_reason", result.status)),
            error=RuntimeError(str(result.error)) if result.error else None,
        )
    )

    _record_delegation_event(
        context,
        event_type=SUBAGENT_RESULT,
        child=child,
        payload={
            "stop_reason": result.status,
            "rounds": 1,
            "tools_used": [tc.get("name") for tc in result.tool_calls],
            "backend": backend_name,
        },
    )

    return {
        "status": "ok" if result.status == "completed" else "failed",
        "agent_id": str(child.id),
        "mode": child.mode,
        "origin": child.origin,
        "depth": child.delegation_depth,
        "label": child.label,
        "answer": result.answer,
        "stop_reason": result.status,
        "diagnostic": result.error,
        "rounds": 1,
        "tools_used": [tc.get("name") for tc in result.tool_calls],
        "backend": backend_name,
    }


async def _subagent(arguments: dict[str, Any], context: ToolContext) -> dict[str, Any]:
    """Delegate a self-contained task to a fresh child agent."""
    mode = str(arguments.get("mode") or "continuable")
    return await _start_child(
        context=context,
        arguments=arguments,
        origin="subagent",
        mode=mode,
        inherited_history=None,
    )


async def _subagent_fork(arguments: dict[str, Any], context: ToolContext) -> dict[str, Any]:
    """Delegate a task to a child that inherits the parent's history."""
    history = _inherited_history(context, int(arguments.get("history_messages") or 10))
    return await _start_child(
        context=context,
        arguments=arguments,
        origin="fork",
        mode="one-shot",
        inherited_history=history,
    )


async def _interrupt_agent(arguments: dict[str, Any], context: ToolContext) -> dict[str, Any]:
    """Stop the current turn of a running child agent."""
    import uuid

    from app.deepspace.services.subagents.orchestration.durable_subagent_manager import (
        get_durable_subagent_manager,
    )

    child = _load_child(context, str(arguments["agent_id"]))
    cancelled_runs = get_durable_subagent_manager().request_cancel(
        require_db(context),
        tenant_id=context.auth.tenant_id,
        user_id=context.auth.user_id,
        conversation_id=context.conversation_id,
        child_id=uuid.UUID(str(child.id)),
    )
    return {
        "status": "accepted",
        "agent_id": str(child.id),
        "message": (
            f"A stop was requested for {cancelled_runs} child run(s) in this owned subtree. "
            "Queued messages stay queued and continuable children remain available for follow-ups."
        ),
    }


async def _list_agents(arguments: dict[str, Any], context: ToolContext) -> dict[str, Any]:
    """List the calling agent's owned child tree without result text."""
    include_completed = bool(arguments.get("include_completed", True))
    rows = (
        require_db(context)
        .execute(
            select(DeepSpaceSubagentRun)
            .where(
                DeepSpaceSubagentRun.tenant_id == context.auth.tenant_id,
                DeepSpaceSubagentRun.user_id == context.auth.user_id,
                DeepSpaceSubagentRun.conversation_id == context.conversation_id,
            )
            .order_by(DeepSpaceSubagentRun.created_at.asc())
        )
        .scalars()
        .all()
    )
    by_parent: dict[str | None, list[DeepSpaceSubagentRun]] = {}
    for child in rows:
        parent_id = str(child.parent_agent_id) if child.parent_agent_id else None
        by_parent.setdefault(parent_id, []).append(child)

    def render(child: DeepSpaceSubagentRun, ancestry: frozenset[str]) -> dict[str, Any] | None:
        child_id = str(child.id)
        if child_id in ancestry:
            # Corrupt/cyclic ancestry must not recurse forever or escape the
            # tenant/conversation-scoped result.
            return None
        descendants = [
            rendered
            for nested in by_parent.get(child_id, [])
            if (rendered := render(nested, ancestry | {child_id})) is not None
        ]
        status = child_reported_status(child)
        if not include_completed and status == CHILD_STATUS_COMPLETED and not descendants:
            return None
        return {
            "agent_id": child_id,
            "parent_agent_id": str(child.parent_agent_id) if child.parent_agent_id else None,
            "label": child.label,
            "mode": child.mode,
            "origin": child.origin,
            "status": status,
            "depth": child.delegation_depth,
            "turn_count": child.turn_count,
            "queued_messages": len(child.pending_messages or []),
            "result_available": bool(child.result_text),
            "children": descendants,
        }

    owner_id = str(context.parent_agent_id) if context.parent_agent_id else None
    agents = [
        rendered
        for child in by_parent.get(owner_id, [])
        if (rendered := render(child, frozenset())) is not None
    ]
    visible_agent_ids: set[uuid.UUID] = set()

    def collect_ids(entries: list[dict[str, Any]]) -> None:
        for entry in entries:
            visible_agent_ids.add(uuid.UUID(entry["agent_id"]))
            collect_ids(entry["children"])

    collect_ids(agents)
    revision = int(
        require_db(context)
        .execute(
            select(func.max(DeepSpaceSessionEvent.seq)).where(
                DeepSpaceSessionEvent.tenant_id == context.auth.tenant_id,
                DeepSpaceSessionEvent.user_id == context.auth.user_id,
                DeepSpaceSessionEvent.conversation_id == context.conversation_id,
                DeepSpaceSessionEvent.event_type.in_(DELEGATION_PROGRESS_EVENT_TYPES),
                (
                    DeepSpaceSessionEvent.subagent_id.in_(visible_agent_ids)
                    if visible_agent_ids
                    else DeepSpaceSessionEvent.subagent_id.is_(None)
                ),
            )
        )
        .scalar()
        or 0
    )
    return {
        "status": "ok",
        "agent_count": len(visible_agent_ids),
        "revision": revision,
        "agents": agents,
    }


async def _get_agent(arguments: dict[str, Any], context: ToolContext) -> dict[str, Any]:
    """Read a child result, optionally waiting a bounded time for completion."""
    agent_id = str(arguments["agent_id"])
    wait_seconds = max(0, min(90, int(arguments.get("wait_timeout_seconds") or 0)))
    if wait_seconds == 0:
        snapshot = _agent_snapshot(_load_child(context, agent_id), db=require_db(context))
        return {"status": "ok", "agent": snapshot}

    deadline = time.monotonic() + wait_seconds
    while True:
        snapshot = await asyncio.to_thread(_del_facade()._load_child_snapshot, context, agent_id)
        if snapshot["status"] not in {"queued", "running"}:
            return {"status": "ok", "agent": snapshot, "wait_timed_out": False}
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            return {"status": "ok", "agent": snapshot, "wait_timed_out": True}
        await asyncio.sleep(min(0.25, remaining))


def _del_facade() -> Any:
    from app.deepspace.services.tools.coordination import delegation as _m

    return _m
