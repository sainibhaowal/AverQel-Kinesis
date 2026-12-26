"""Delegation tools: DeepSpace's multi-agent surface.

A root agent can start a child, and a child can be continued, stopped, and
listed.  Two delegation shapes exist and they differ in what the child
inherits:

``subagent``
    A fresh child with its own context.  It answers the task on its own and
    can be continued afterwards with ``send_message``.

``subagent_fork``
    A child that inherits the parent's recent history, so it can act on the
    conversation the parent is already in.  It answers once and ends.

Both honour the deployment's depth limit, so a root agent cannot start a
child that starts another child unless the deployment allows it.
"""

from __future__ import annotations

import asyncio
import logging
import time
import uuid
from typing import Any, Literal

from pydantic import Field
from sqlalchemy import func, select, update

from app.deepspace.models.conversations.session_event import DeepSpaceSessionEvent
from app.deepspace.models.planning.subagent import DeepSpaceSubagentRun
from app.deepspace.models.workspace.workspace_file import DeepSpaceWorkspaceFile
from app.deepspace.services.permissions.tool_registry import ToolArguments
from app.deepspace.services.sessions.session_events import (
    SUBAGENT_DESCRIPTOR,
    SUBAGENT_END,
    SUBAGENT_PRESET,
    SUBAGENT_RESULT,
    SUBAGENT_SPAWN,
    SUBAGENT_START,
    TOOL_CALL,
    TOOL_RESULT,
    SessionEventStore,
)
from app.deepspace.services.subagents.orchestration.subagent_lifecycle import (
    ActivationObserver,
    SubagentRunEndInfo,
    SubagentRunInfo,
    create_activation_observer,
    create_lifecycle_emitter,
)
from app.deepspace.services.subagents.orchestration.subagent_lifecycle import (
    SubagentResult as LifecycleResult,
)
from app.deepspace.services.subagents.orchestration.subagent_providers import (
    SubagentResult as ProviderResult,
)
from app.deepspace.services.subagents.orchestration.subagent_providers import (
    SubagentRunSpec,
    get_provider,
)
from app.deepspace.services.subagents.orchestration.subagent_runner import (
    CHILD_STATUS_COMPLETED,
    build_child_descriptor,
    child_reported_status,
    child_tool_names,
    effective_delegation_depth,
    new_child_record,
)
from app.deepspace.services.tools._base import (
    NativeToolSpec,
    ToolContext,
    array_property,
    boolean_property,
    define_native_tool,
    integer_property,
    require_db,
    string_property,
)
from app.platform.database.session import managed_db_session, set_db_tenant_context

#: The largest number of turns a continuable child may accumulate.
MAX_CHILD_TURNS = 50


#: The largest number of messages one child may have queued.
MAX_PENDING_MESSAGES = 1000


logger = logging.getLogger(__name__)


#: The largest number of children one conversation may hold at once.
DEFAULT_MAX_CHILDREN = 100


# ``list_agents.revision`` is a coordination cursor, not a conversation
# cursor. Parent tool-call/result events must not make an unchanged child
# roster look new to a polling model.
DELEGATION_PROGRESS_EVENT_TYPES = frozenset(
    {
        SUBAGENT_DESCRIPTOR,
        SUBAGENT_END,
        SUBAGENT_PRESET,
        SUBAGENT_RESULT,
        SUBAGENT_SPAWN,
        SUBAGENT_START,
    }
)


class SubagentArguments(ToolArguments):
    """Delegate a self-contained task to a child agent."""

    description: str = Field(min_length=1, max_length=255)
    task: str = Field(min_length=1, max_length=20_000)
    mode: Literal["one-shot", "continuable"] = "continuable"
    provider: str | None = Field(default=None, max_length=100)
    model: str | None = Field(default=None, max_length=200)
    persona: str | None = Field(default=None, max_length=4_000)
    agent_preset: str | None = Field(default=None, max_length=100)
    tool_allow: list[str] | None = Field(default=None, max_length=64)
    tool_deny: list[str] | None = Field(default=None, max_length=64)
    skill_allow: list[str] | None = Field(default=None, max_length=64)
    skill_deny: list[str] | None = Field(default=None, max_length=64)
    # Backend selection: "in-process" queues to Celery; "in-process-inline" runs
    # the child turn directly in this process and returns the answer immediately.
    backend: (
        Literal[
            "in-process",
            "in-process-inline",
            "acp",
            "claude-code",
            "codex",
            "dsh-sdk",
            "kinesis-sdk",
        ]
        | None
    ) = None
    backend_config: dict[str, Any] | None = None
    workspace: Literal["inherit", "worktree"] = "inherit"


class SubagentForkArguments(SubagentArguments):
    """Delegate a task to a child that inherits the parent's history."""

    mode: Literal["one-shot"] = "one-shot"
    history_messages: int | None = Field(default=None, ge=0, le=40)


class SendMessageArguments(ToolArguments):
    """Send a message to a continuable child agent."""

    agent_id: str = Field(min_length=1, max_length=64)
    message: str = Field(min_length=1, max_length=20_000)
    attachment_file_ids: list[uuid.UUID] = Field(default_factory=list, max_length=10)


class InterruptAgentArguments(ToolArguments):
    """Stop the current turn of a running child agent."""

    agent_id: str = Field(min_length=1, max_length=64)


class ListAgentsArguments(ToolArguments):
    """List the child agents of the current conversation."""

    include_completed: bool = True


class GetAgentArguments(ToolArguments):
    """Read or wait briefly for the detailed result of one child agent."""

    agent_id: str = Field(min_length=1, max_length=64)
    wait_timeout_seconds: int = Field(default=0, ge=0, le=90)


def _dispatch_child_turn(
    context: ToolContext,
    *,
    child: DeepSpaceSubagentRun,
) -> bool:
    """Dispatch one turn for a child that has just received a message.

    The turn runs in the worker, so it survives the parent's turn and works
    for a child that was continued in a later process.  A dispatch failure is
    reported and the message stays queued, so the child still runs it on its
    next turn.

    Args:
        context: The calling request's tool context.
        child: The child that received the message.

    Returns:
        Whether the turn was dispatched.
    """
    try:
        from app.deepspace.workers.subagent_tasks import run_subagent_turn_task
        from app.platform.worker.celery_app import celery_app

        # The message is already committed to the child row. Passing a second
        # copy in the broker payload could make duplicate deliveries execute
        # the same work twice after a retry.
        payload = {
            "tenant_id": str(context.auth.tenant_id),
            "user_id": str(context.auth.user_id),
            "conversation_id": str(context.conversation_id),
            "child_id": str(child.id),
            "activation_run_id": str(uuid.uuid4()),
            "roles": sorted(str(role) for role in (getattr(context.auth, "roles", ()) or ())),
            "permissions": sorted(
                str(permission) for permission in (getattr(context.auth, "permissions", ()) or ())
            ),
        }
        if bool(getattr(celery_app.conf, "task_always_eager", False)):
            # Celery eager mode executes apply_async inline. The bounded local
            # executor preserves the desktop's no-external-worker setup while
            # allowing the parent turn to continue immediately.
            from app.deepspace.services.subagents.orchestration.local_subagent_dispatch import (
                submit_local_subagent_task,
            )

            return submit_local_subagent_task(run_subagent_turn_task.run, kwargs=payload)
        run_subagent_turn_task.apply_async(kwargs=payload)
    except Exception:  # noqa: BLE001
        logger.warning("DeepSpace subagent turn dispatch failed", exc_info=True)
        return False
    return True


def _record_delegation_event(
    context: ToolContext,
    *,
    event_type: str,
    child: DeepSpaceSubagentRun,
    payload: dict[str, Any],
) -> None:
    """Append one delegation event to the conversation's typed log.

    A failure to append must never fail the delegation, so a storage problem
    is reported and the call continues.

    Args:
        context: The calling request's tool context.
        event_type: The event name.
        child: The child the event concerns.
        payload: The event's data.
    """
    try:
        SessionEventStore(require_db(context)).append(
            tenant_id=context.auth.tenant_id,
            user_id=context.auth.user_id,
            conversation_id=context.conversation_id,
            event_type=event_type,
            payload=payload,
            run_id=context.run_id,
            subagent_id=child.id,
            turn=child.delegation_depth,
            tool_name="subagent",
        )
        require_db(context).commit()
    except Exception:  # noqa: BLE001
        try:
            require_db(context).rollback()
        except Exception:  # noqa: BLE001
            pass


def _activation_observer(
    context: ToolContext,
    child: DeepSpaceSubagentRun,
    *,
    provider: str,
    run_id: str,
) -> ActivationObserver:
    """Create a lifecycle observer that persists safe child activation edges."""
    emitter = create_lifecycle_emitter(context)

    def persist(name: str, info: Any, _parent: Any) -> None:
        if isinstance(info, SubagentRunInfo):
            payload = {
                "activation_run_id": info.run_id,
                "provider": info.provider,
                "child_id": info.id,
                "local": info.local,
            }
        elif isinstance(info, SubagentRunEndInfo):
            payload = {
                "activation_run_id": info.run_id,
                "provider": provider,
                "child_id": str(child.id),
                "stop_reason": info.stop_reason,
                # Provider diagnostics remain available through get_agent; do
                # not duplicate potentially sensitive stderr in the event log.
                "has_error": info.error is not None,
            }
        else:
            return
        _record_delegation_event(
            context,
            event_type=name,
            child=child,
            payload=payload,
        )

    emitter.register(persist)
    return create_activation_observer(
        emitter,
        provider,
        str(child.id),
        parent=None,
        run_id=run_id,
    )


def _parse_agent_id(raw: str) -> uuid.UUID:
    """Parse a child agent identity.

    Args:
        raw: The identity the model supplied.

    Returns:
        The parsed identity.

    Raises:
        ValueError: When the identity is not a UUID.
    """
    try:
        return uuid.UUID(str(raw).strip())
    except ValueError as exc:
        raise ValueError("The agent id is not a valid identifier.") from exc


def _load_child(context: ToolContext, agent_id: str) -> DeepSpaceSubagentRun:
    """Load one direct child owned by the calling agent.

    Args:
        context: The calling request's tool context.
        agent_id: The identity the model supplied.

    Returns:
        The child record.

    Raises:
        ValueError: When the identity is unknown to this conversation.
    """
    parsed = _parse_agent_id(agent_id)
    child = (
        require_db(context)
        .execute(
            select(DeepSpaceSubagentRun).where(
                DeepSpaceSubagentRun.id == parsed,
                DeepSpaceSubagentRun.tenant_id == context.auth.tenant_id,
                DeepSpaceSubagentRun.user_id == context.auth.user_id,
                DeepSpaceSubagentRun.conversation_id == context.conversation_id,
                DeepSpaceSubagentRun.parent_agent_id == context.parent_agent_id,
            )
        )
        .scalar_one_or_none()
    )
    if child is None:
        raise ValueError("No child agent with that id belongs to this conversation.")
    return child


def _load_child_snapshot(context: ToolContext, agent_id: str) -> dict[str, Any]:
    """Read a fresh, identity-scoped child snapshot for bounded waits."""
    parsed = _parse_agent_id(agent_id)
    with managed_db_session() as db:
        set_db_tenant_context(db, context.auth.tenant_id)
        child = db.execute(
            select(DeepSpaceSubagentRun).where(
                DeepSpaceSubagentRun.id == parsed,
                DeepSpaceSubagentRun.tenant_id == context.auth.tenant_id,
                DeepSpaceSubagentRun.user_id == context.auth.user_id,
                DeepSpaceSubagentRun.conversation_id == context.conversation_id,
                DeepSpaceSubagentRun.parent_agent_id == context.parent_agent_id,
            )
        ).scalar_one_or_none()
        if child is None:
            raise ValueError("No child agent with that id belongs to this conversation.")
        return _agent_snapshot(child, db=db)


def _recent_child_activity(
    db: Any, child: DeepSpaceSubagentRun, *, limit: int = 8
) -> list[dict[str, Any]]:
    """Read the child's latest mid-run tool calls and results safely within tenant scope."""
    if db is None or not hasattr(db, "execute"):
        return []
    try:
        rows = (
            db.execute(
                select(DeepSpaceSessionEvent)
                .where(
                    DeepSpaceSessionEvent.tenant_id == child.tenant_id,
                    DeepSpaceSessionEvent.user_id == child.user_id,
                    DeepSpaceSessionEvent.conversation_id == child.conversation_id,
                    DeepSpaceSessionEvent.subagent_id == child.id,
                    DeepSpaceSessionEvent.event_type.in_((TOOL_CALL, TOOL_RESULT)),
                )
                .order_by(DeepSpaceSessionEvent.seq.desc())
                .limit(limit)
            )
            .scalars()
            .all()
        )
    except Exception:  # noqa: BLE001
        return []
    activity: list[dict[str, Any]] = []
    for row in reversed(rows):
        raw_payload = getattr(row, "payload", None)
        payload = raw_payload if isinstance(raw_payload, dict) else {}
        entry: dict[str, Any] = {
            "event": row.event_type,
            "tool_name": row.tool_name,
        }
        if "status" in payload:
            entry["status"] = payload["status"]
        if "duration_ms" in payload:
            entry["duration_ms"] = payload["duration_ms"]
        if "error" in payload and payload["error"]:
            entry["error"] = str(payload["error"])[:300]
        activity.append(entry)
    return activity


def _agent_snapshot(child: DeepSpaceSubagentRun, *, db: Any = None) -> dict[str, Any]:
    """Build the bounded, model-visible details for one child."""
    snapshot: dict[str, Any] = {
        "agent_id": str(child.id),
        "label": child.label,
        "mode": child.mode,
        "origin": child.origin,
        "status": child_reported_status(child),
        "depth": child.delegation_depth,
        "turn_count": child.turn_count,
        "stop_reason": child.stop_reason,
        "queued_messages": len(child.pending_messages or []),
        "answer": (child.result_text or "")[:20_000],
        "diagnostic": child.last_error,
    }
    if db is not None:
        activity = _recent_child_activity(db, child)
        if activity:
            snapshot["recent_activity"] = activity
    return snapshot


def _child_count(context: ToolContext) -> int:
    """Count the children the calling conversation already holds."""
    return int(
        require_db(context)
        .execute(
            select(DeepSpaceSubagentRun.id).where(
                DeepSpaceSubagentRun.tenant_id == context.auth.tenant_id,
                DeepSpaceSubagentRun.user_id == context.auth.user_id,
                DeepSpaceSubagentRun.conversation_id == context.conversation_id,
                DeepSpaceSubagentRun.parent_agent_id == context.parent_agent_id,
            )
        )
        .scalars()
        .all()
        .__len__()
    )


def _max_children(context: ToolContext) -> int:
    """Read the deployment's child cap."""
    return int(getattr(context.settings, "deepspace_subagent_max_children", DEFAULT_MAX_CHILDREN))


def _max_depth(context: ToolContext) -> int:
    """Read the delegation depth limit the conversation runs under.

    The limit is the smaller of the deployment's own limit and the one the
    conversation's agent mode allows, so a mode may only narrow what the
    deployment allows.

    Args:
        context: The calling request's tool context.

    Returns:
        The depth limit.
    """
    return effective_delegation_depth(context)


def _inherited_history(context: ToolContext, message_count: int) -> list[dict[str, Any]]:
    """Collect the parent's recent history for a forked child.

    Args:
        context: The calling request's tool context.
        message_count: The number of recent messages to inherit.

    Returns:
        The inherited messages, oldest first.
    """
    if message_count <= 0:
        return []
    from app.deepspace.models.conversations.message import Message

    # A message carries no tenant or user of its own; it belongs to the
    # conversation, and the conversation is the authorized scope.
    rows = (
        require_db(context)
        .execute(
            select(Message)
            .where(Message.conversation_id == context.conversation_id)
            .order_by(Message.created_at.desc())
            .limit(message_count)
        )
        .scalars()
        .all()
    )
    history: list[dict[str, Any]] = []
    for message in reversed(rows):
        if message.role not in {"user", "assistant"}:
            continue
        content = message.active_version.content if message.active_version else message.content
        if content and content.strip():
            history.append({"role": message.role, "content": content})
    return history


def _delegation_skill_scope(
    context: ToolContext,
    *,
    child_id: uuid.UUID,
    arguments: dict[str, Any],
) -> Any:
    """Resolve the skill visibility a delegated child inherits.

    A child always begins with what its parent can see.  When the parent
    names ``skill_allow`` or ``skill_deny``, the child gets a new node that
    narrows that set; without either, it keeps the parent's scope unchanged.

    Args:
        context: The calling agent's tool context.
        child_id: The durable child identity, used as the scope key.
        arguments: The validated delegation arguments.

    Returns:
        The child's scope, or None when the parent is unrestricted.
    """
    from app.deepspace.services.skills.skill_scope import child_scope, root_scope

    inherited = getattr(context, "skill_scope", None)
    granted = arguments.get("skill_allow")
    revoked = arguments.get("skill_deny") or ()
    if granted is None and not revoked:
        return inherited
    parent = inherited if inherited is not None else root_scope("delegation-root")
    return child_scope(
        parent,
        f"subagent:{child_id}",
        granted=granted,
        revoked=revoked,
    )


def _record_skill_scope(child: DeepSpaceSubagentRun, scope: Any) -> None:
    """Persist one child's effective skill visibility in its descriptor."""
    from app.deepspace.services.skills.skill_scope import scope_to_payload

    payload = scope_to_payload(scope)
    descriptor = dict(child.descriptor or {})
    if payload is None:
        descriptor.pop("skillScope", None)
    else:
        descriptor["skillScope"] = payload
    child.descriptor = descriptor


SUBAGENT_DESCRIPTION = (
    "Delegate a self-contained, isolated task to an autonomous child agent and receive its answer. "
    "Each child runs in its own isolated context with full workspace tools unless filtered, and "
    "NEVER sees other sibling children's outputs or progress. Do not instruct parallel children to "
    "depend on each other's findings in the same turn—give each child a distinct, independent slice "
    "or wait for earlier results before delegating dependent work. Omit tool_allow by default so the "
    "child inherits the full toolset like the parent. Use mode 'continuable' for follow-up messages."
)


SUBAGENT_FORK_DESCRIPTION = (
    "Delegate a task to a child agent that inherits this conversation's recent "
    "history, so it can act on the context you already have. The child answers "
    "once and ends."
)


SEND_MESSAGE_DESCRIPTION = (
    "Send a message to a continuable child agent by its id. Optionally attach "
    "up to 10 supported image file IDs from this conversation. A running child "
    "can pick up the message between model rounds; otherwise it runs on the "
    "next turn. This call does not return the child's answer."
)


INTERRUPT_AGENT_DESCRIPTION = (
    "Request cancellation of a child agent's current turn by its id. Only the "
    "current turn stops; queued messages stay queued and the child stays "
    "available for follow-ups."
)


LIST_AGENTS_DESCRIPTION = (
    "List a compact child-agent roster with stable ids, status, depth, and a result_available flag. "
    "Do not poll repeatedly. Use get_agent with wait_timeout_seconds (1-90) to wait once for a "
    "running child, or omit it to read the current status immediately."
)


GET_AGENT_DESCRIPTION = (
    "Read one child agent's detailed status and answer by the id returned from list_agents. "
    "Optionally set wait_timeout_seconds to 1-90 to wait once for queued/running work; the "
    "result says whether the wait timed out."
)

__all__ = [
    "ActivationObserver",
    "Any",
    "CHILD_STATUS_COMPLETED",
    "DEFAULT_MAX_CHILDREN",
    "DELEGATION_PROGRESS_EVENT_TYPES",
    "DeepSpaceSessionEvent",
    "DeepSpaceSubagentRun",
    "DeepSpaceWorkspaceFile",
    "Field",
    "GET_AGENT_DESCRIPTION",
    "GetAgentArguments",
    "INTERRUPT_AGENT_DESCRIPTION",
    "InterruptAgentArguments",
    "LIST_AGENTS_DESCRIPTION",
    "LifecycleResult",
    "ListAgentsArguments",
    "Literal",
    "MAX_CHILD_TURNS",
    "MAX_PENDING_MESSAGES",
    "NativeToolSpec",
    "ProviderResult",
    "SEND_MESSAGE_DESCRIPTION",
    "SUBAGENT_DESCRIPTION",
    "SUBAGENT_DESCRIPTOR",
    "SUBAGENT_END",
    "SUBAGENT_FORK_DESCRIPTION",
    "SUBAGENT_PRESET",
    "SUBAGENT_RESULT",
    "SUBAGENT_SPAWN",
    "SUBAGENT_START",
    "SendMessageArguments",
    "SessionEventStore",
    "SubagentArguments",
    "SubagentForkArguments",
    "SubagentRunEndInfo",
    "SubagentRunInfo",
    "SubagentRunSpec",
    "TOOL_CALL",
    "TOOL_RESULT",
    "ToolArguments",
    "ToolContext",
    "_activation_observer",
    "_agent_snapshot",
    "_child_count",
    "_delegation_skill_scope",
    "_dispatch_child_turn",
    "_inherited_history",
    "_load_child",
    "_load_child_snapshot",
    "_max_children",
    "_max_depth",
    "_parse_agent_id",
    "_recent_child_activity",
    "_record_delegation_event",
    "_record_skill_scope",
    "array_property",
    "asyncio",
    "boolean_property",
    "build_child_descriptor",
    "child_reported_status",
    "child_tool_names",
    "create_activation_observer",
    "create_lifecycle_emitter",
    "define_native_tool",
    "effective_delegation_depth",
    "func",
    "get_provider",
    "integer_property",
    "logger",
    "logging",
    "managed_db_session",
    "new_child_record",
    "require_db",
    "select",
    "set_db_tenant_context",
    "string_property",
    "time",
    "update",
    "uuid",
]
