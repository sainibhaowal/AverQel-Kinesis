"""The DeepSpace delegated child agent loop.

A child is a small, self-contained agent that runs inside its parent's tool
call.  It reuses the parent's provider selection, the parent's tool
executor, and the same native tool registry, so a child's tools behave
exactly like the parent's.  What it does not reuse is the parent's streaming
turn: the parent's turn produces browser-facing SSE frames, while a child only
has to produce an answer for its parent.

The loop is deliberately small.  It resolves a model, sends the task, runs
whatever tools the model asks for, and stops when the model answers or the
round budget is spent.
"""

from __future__ import annotations

import asyncio
import contextlib
import json
import logging
import time
import uuid
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field, replace
from datetime import UTC, datetime
from typing import TYPE_CHECKING, Any, cast

from app.core.ids import generate_uuid7_with_fallback
from app.deepspace.models.planning.subagent import DeepSpaceSubagentRun
from app.deepspace.services.context.execution.execution_batches import plan_execution_batches
from app.deepspace.services.context.guards.reasoning_privacy import redact_reasoning_text
from app.deepspace.services.mcp.mcp_tool_broker import (
    MCP_BROKER_TOOL,
    MCP_BROKER_TOOL_NAMES,
    MCPToolBroker,
)
from app.deepspace.services.permissions.tool_requirements import (
    requires_connected_service_action,
    requires_tool_execution,
)
from app.deepspace.services.sessions.session_events import (
    SUBAGENT_MODEL_MESSAGE,
    SUBAGENT_THINKING,
    TOOL_CALL,
    TOOL_RESULT,
    SessionEventStore,
)
from app.providers.services.capabilities.reasoning_capabilities import (
    supports_required_tool_choice,
    uses_deepseek_reasoning_protocol,
)
from app.providers.services.core.base import ProviderRequestError
from app.providers.services.core.types import ChatGenerateRequest, ChatGenerateResponse

if TYPE_CHECKING:
    # The preset service imports the tool package, which imports this
    # module, so the preset types are read for typing only and the runtime
    # import happens inside the functions that need them.
    from app.deepspace.services.plugins.presets import PresetResolution
    from app.deepspace.services.tools._base import ToolContext


logger = logging.getLogger(__name__)


#: The default maximum number of provider rounds one child turn may spend.
#: Configured via ``settings.deepspace_subagent_max_rounds`` (``0`` selects
#: ``ADAPTIVE_CHILD_MAX_ROUNDS``).
MAX_CHILD_ROUNDS = 64


ADAPTIVE_CHILD_MAX_ROUNDS = 200


MAX_IDENTICAL_CHILD_TOOL_REPEATS = 3


FORCE_SUMMARY_CHILD_TOOL_REPEATS = 5


STEERING_POLL_INTERVAL_SECONDS = 0.5


#: The largest task text one delegation may carry.
MAX_TASK_CHARS = 20_000


#: The largest number of history entries a child keeps between turns.
MAX_TURN_HISTORY_EXCHANGES = 40


#: The largest answer a child may return to its parent.
MAX_RESULT_CHARS = 20_000


MAX_CHILD_IMAGE_COUNT = 10


MAX_CHILD_IMAGE_DATA_URL_CHARS = 16 * 1024 * 1024


#: The delegation tools a child never receives, so a child cannot delegate
#: further and the recursion budget stays with the root agent.
DELEGATION_TOOL_NAMES = frozenset(
    {"subagent", "subagent_fork", "send_message", "interrupt_agent", "list_agents", "get_agent"}
)


#: The tools that run a child's turn inside the caller's own call.
CHILD_TURN_TOOL_NAMES = frozenset({"subagent", "subagent_fork"})


#: The team tools a child never receives.  A delegated child is not a
#: teammate, so it neither addresses the team nor reads the team's board.
TEAM_TOOL_NAMES = frozenset(
    {
        "spawn_teammate",
        "team_send_message",
        "list_teammates",
        "team_list_members",
        "team_get_member",
        "wait_agent",
        "team_task_create",
        "team_task_list",
        "team_task_update",
    }
)


#: The tools a child never receives because a child has no channel to the
#: user.  A question asked by a child would never reach them.
CHILD_EXCLUDED_TOOL_NAMES = frozenset({"ask_user"})


#: The system prompt a child runs under.
CHILD_SYSTEM_PROMPT = (
    """You are an autonomous delegated worker inside AverQel's DeepSpace workspace.

You were started by the parent agent with a self-contained goal in your own
isolated context. Work independently, complete the exact deliverables you were
assigned using your tools directly, and report concrete verified results back
to the parent agent. You do not communicate with the user or see sibling agents'
private work.

Execution rules:
- Use your full permitted toolset directly (for example web_search, web_fetch,
  read, write, edit, glob, grep, bash) just like the main agent. When asked to
  create or update a file, actually write/edit it cleanly rather than only
  describing it in text.
- Batch independent read, search, fetch, or inspection calls in the same round
  so they execute in parallel instead of wasting rounds one by one.
- Keep writes ordered and verify key changes or outputs before declaring done.
- Do not repeat the same failing or unchanged tool call; switch strategy or
  finish with what you verified.
- Work strictly from your own tool results. Never invent tool results, file
  paths, command outputs, or URLs. When a tool is unavailable, state it plainly.
- If a wrap-up notice arrives before completion, summarize everything completed,
  exact verified evidence/paths, and any remaining steps cleanly so work can
  continue without losing progress.
""".strip()
)


@dataclass(slots=True)
class SubagentOutcome:
    """The result of one delegated child turn."""

    #: The child's answer.
    text: str
    #: Why the turn ended: ``completed``, ``error``, ``cancelled``, or
    #: ``max_rounds``.
    stop_reason: str
    #: The failure detail, when the turn did not complete cleanly.
    diagnostic: str | None = None
    #: The number of provider rounds the turn used.
    rounds: int = 0
    #: The tools the child called.
    tool_calls: int = 0
    #: The tools the child called, by name.
    called_tools: list[str] = field(default_factory=list)

    def as_dict(self) -> dict[str, Any]:
        """Return the JSON-serializable projection of this outcome."""
        return {
            "text": self.text,
            "stop_reason": self.stop_reason,
            "diagnostic": self.diagnostic,
            "rounds": self.rounds,
            "tool_calls": self.tool_calls,
            "called_tools": self.called_tools,
        }


def tool_filter_for_child(child: DeepSpaceSubagentRun) -> dict[str, list[str]]:
    """Read the tool restriction a child was started with.

    Args:
        child: The durable child record.

    Returns:
        The ``allow`` and ``deny`` name lists, each possibly empty.
    """
    raw = child.tool_filter if isinstance(child.tool_filter, dict) else {}
    allow = [str(item) for item in _name_list(raw.get("allow")) if str(item)]
    deny = [str(item) for item in _name_list(raw.get("deny")) if str(item)]
    return {"allow": allow, "deny": deny}


def _name_list(value: object) -> list[object]:
    """Read one tool-name list out of a stored filter.

    Args:
        value: The stored value, which may be absent or malformed.

    Returns:
        The names, or an empty list when the value is not a list.
    """
    if not isinstance(value, list):
        return []
    return [item for item in value if isinstance(item, str)]


#: Workspace/bridge tool names that map directly onto DeepSpace native tools.
_CHILD_TOOL_ALIASES: dict[str, str] = {
    "fs_read": "read",
    "fs_glob": "glob",
    "fs_grep": "grep",
    "fs_write": "write",
    "fs_edit": "edit",
    "fs_str_replace": "edit",
    "fs_delete": "delete",
    "fs_stat": "stat",
}


def _normalize_child_tool_names(raw_names: list[str]) -> set[str]:
    """Expand averqel__/fs_* aliases alongside explicit tool allow/deny names."""
    expanded: set[str] = set()
    for raw in raw_names:
        name = str(raw or "").strip()
        if not name:
            continue
        expanded.add(name)
        unprefixed = name[len("averqel__") :] if name.startswith("averqel__") else name
        expanded.add(unprefixed)
        mapped = _CHILD_TOOL_ALIASES.get(unprefixed) or _CHILD_TOOL_ALIASES.get(name)
        if mapped:
            expanded.add(mapped)
    return expanded


def child_tool_names(
    registry: Any,
    child: DeepSpaceSubagentRun,
    *,
    max_depth: int | None = None,
    allowed_names: set[str] | None = None,
    teammate: bool = False,
) -> list[str]:
    """List the tools one child may call.

    The delegation tools are offered only while the child is above the
    deployment's depth limit, so a root can delegate to a child that
    delegates once more without exceeding the configured recursion cap.
    The team tools are offered only to a teammate, because a delegated child
    is not on the team, and the question tool is never offered, because a
    child has no channel to the user.  The parent's agent mode narrows the
    catalogue the child starts from, and the child's own allow/deny filter
    decides what else is visible.

    Args:
        registry: The native tool registry.
        child: The durable child record.
        max_depth: The delegation depth limit.  ``None`` keeps the
            delegation tools out of every child.
        allowed_names: The tools the parent's agent mode permits, or None
            for every tool.
        teammate: Whether the child works as a named teammate of the team.

    Returns:
        The tool names the child may call, in a stable order.
    """
    restriction = tool_filter_for_child(child)
    allow = _normalize_child_tool_names(restriction["allow"])
    deny = _normalize_child_tool_names(restriction["deny"])
    can_delegate = max_depth is not None and int(child.delegation_depth or 0) < int(max_depth)
    names: list[str] = []
    for name in sorted(registry.names()):
        if name in DELEGATION_TOOL_NAMES and not can_delegate:
            continue
        if name in CHILD_EXCLUDED_TOOL_NAMES:
            continue
        if name in TEAM_TOOL_NAMES and not teammate:
            continue
        if name == "get_tool_result":
            continue
        if name == "discover_tools":
            continue
        if allowed_names is not None and name not in allowed_names:
            continue
        if allow and name not in allow:
            continue
        if name in deny:
            continue
        names.append(name)
    return names


def child_is_teammate(context: ToolContext, child: DeepSpaceSubagentRun) -> bool:
    """Report whether the child works as a named teammate of the team.

    A teammate is a continuable child with a row in the team table, and it
    reads the team's board, so it keeps the team tools.

    Args:
        context: The calling request's tool context.
        child: The durable child record.

    Returns:
        Whether the child is a teammate of the conversation's team.
    """
    db = context.db
    if db is None:
        return False
    from sqlalchemy import select

    from app.deepspace.models.planning.agent_team import TeamMember

    try:
        found = db.execute(
            select(TeamMember.id)
            .where(
                TeamMember.child_id == child.id,
                TeamMember.tenant_id == child.tenant_id,
                TeamMember.user_id == child.user_id,
                TeamMember.conversation_id == child.conversation_id,
            )
            .limit(1)
        ).scalar()
    except Exception:  # noqa: BLE001
        logger.warning("The child's teammate record could not be read", exc_info=True)
        return False
    return found is not None


def effective_preset(context: ToolContext) -> PresetResolution | None:
    """Resolve the agent preset the conversation runs.

    The preset is a per-conversation state, recorded in the typed session
    log, so a child inherits the mode its parent runs in.

    Args:
        context: The calling request's tool context.

    Returns:
        The resolution, or None when it could not be read.
    """
    from app.deepspace.services.plugins.presets import (
        PresetNotFoundError,
        effective_preset_resolution,
        resolve_preset,
        strictest_sandbox_mode,
    )

    db = context.db
    if db is None:
        return None
    try:
        parent_resolution = effective_preset_resolution(
            db=db,
            tenant_id=context.auth.tenant_id,
            user_id=context.auth.user_id,
            conversation_id=context.conversation_id,
            settings=context.settings,
        )
    except Exception:  # noqa: BLE001
        logger.warning("DeepSpace agent preset could not be read", exc_info=True)
        return None

    child_preset_id = str(context.agent_preset_override or "").strip()
    if not child_preset_id:
        return parent_resolution
    try:
        child_resolution = resolve_preset(child_preset_id, settings=context.settings)
    except (PresetNotFoundError, ValueError) as exc:
        # A malformed persisted override must fail closed instead of silently
        # reverting to the broader conversation preset.
        raise RuntimeError(f"The child agent preset {child_preset_id!r} is unavailable.") from exc

    parent_tools = parent_resolution.tool_allowlist
    child_tools = child_resolution.tool_allowlist
    if parent_tools is None:
        effective_tools = child_tools
    elif child_tools is None:
        effective_tools = parent_tools
    else:
        parent_tool_set = set(parent_tools)
        effective_tools = tuple(name for name in child_tools if name in parent_tool_set)
    spill_values = [
        value
        for value in (
            parent_resolution.spill_threshold_chars,
            child_resolution.spill_threshold_chars,
        )
        if value is not None
    ]
    return replace(
        child_resolution,
        tool_allowlist=effective_tools,
        ptc_enabled=parent_resolution.ptc_enabled and child_resolution.ptc_enabled,
        subagent_max_depth=min(
            parent_resolution.subagent_max_depth,
            child_resolution.subagent_max_depth,
        ),
        sandbox_mode=strictest_sandbox_mode(
            parent_resolution.sandbox_mode,
            child_resolution.sandbox_mode,
        ),
        reasoning_effort=(child_resolution.reasoning_effort or parent_resolution.reasoning_effort),
        spill_threshold_chars=min(spill_values) if spill_values else None,
    )


def effective_delegation_depth(context: ToolContext) -> int:
    """Return the delegation depth one conversation may use.

    The depth is the smaller of the deployment's own limit and the one the
    conversation's agent mode allows, so a mode may only narrow what the
    deployment allows.

    Args:
        context: The calling request's tool context.

    Returns:
        The depth limit.
    """
    deployment_depth = int(getattr(context.settings, "deepspace_subagent_max_depth", 1))
    resolution = effective_preset(context)
    if resolution is None:
        return deployment_depth
    return min(deployment_depth, int(resolution.subagent_max_depth))


def _parent_allowed_tools(context: ToolContext) -> set[str] | None:
    """Return the tools the conversation's agent mode permits.

    Args:
        context: The calling request's tool context.

    Returns:
        The permitted tool names, or None when the mode permits every tool.
    """
    resolution = effective_preset(context)
    if resolution is None or resolution.tool_allowlist is None:
        return None
    return set(resolution.tool_allowlist)


def _history_entries(value: object) -> list[dict[str, str]]:
    """Read a child's stored exchanges as message records.

    Args:
        value: The stored history, which may be absent or malformed.

    Returns:
        The user and assistant records, in order.
    """
    if not isinstance(value, list):
        return []
    entries: list[dict[str, str]] = []
    for entry in value:
        if not isinstance(entry, dict):
            continue
        role = str(entry.get("role") or "")
        if role not in {"user", "assistant"}:
            continue
        entries.append({"role": role, "content": str(entry.get("content") or "")})
    return entries


def _effective_child_max_rounds(context: ToolContext) -> int:
    """Resolve the child round ceiling from deployment settings."""
    raw = getattr(getattr(context, "settings", None), "deepspace_subagent_max_rounds", None)
    if raw is None:
        return MAX_CHILD_ROUNDS
    value = int(raw)
    if value <= 0:
        return ADAPTIVE_CHILD_MAX_ROUNDS
    return max(1, value)


def _emit_child_activity(context: ToolContext, payload: dict[str, Any]) -> None:
    """Forward structured child timeline events when a parent sink is attached."""
    cb = getattr(context, "activity_callback", None)
    if cb is None:
        return
    with contextlib.suppress(Exception):
        cb(payload)


def _record_turn_exchange(child: DeepSpaceSubagentRun, *, task: str, answer: str) -> None:
    """Append one exchange to a child's own history.

    The history is what a continued child reads, so it holds the task the
    child was given and the answer it produced.

    Args:
        child: The durable child record.
        task: The task the child was given.
        answer: The answer the child produced.
    """
    history = list(child.turn_history or [])
    history.append({"role": "user", "content": task})
    history.append({"role": "assistant", "content": answer})
    child.turn_history = history[-MAX_TURN_HISTORY_EXCHANGES:]


#: The status a child record carries before it has worked.
#:
#: A child that was delegated runs at once, so it starts as ``running``.  A
#: child that waits for a message starts as ``idle``, because it exists and
#: is not working.
CHILD_STATUS_RUNNING = "running"


#: The status a child record carries while it waits for work.
#:
#: The record carries the child's work state, not the state of the work it
#: was given.  A child that finished its last turn waits, so its record says
#: ``idle``, and the product reports ``completed`` for it.
CHILD_STATUS_IDLE = "idle"


#: The status the product reports for a child whose last turn completed.
CHILD_STATUS_COMPLETED = "completed"

__all__ = [
    "ADAPTIVE_CHILD_MAX_ROUNDS",
    "Any",
    "Awaitable",
    "CHILD_EXCLUDED_TOOL_NAMES",
    "CHILD_STATUS_COMPLETED",
    "CHILD_STATUS_IDLE",
    "CHILD_STATUS_RUNNING",
    "CHILD_SYSTEM_PROMPT",
    "CHILD_TURN_TOOL_NAMES",
    "Callable",
    "ChatGenerateRequest",
    "ChatGenerateResponse",
    "DELEGATION_TOOL_NAMES",
    "DeepSpaceSubagentRun",
    "FORCE_SUMMARY_CHILD_TOOL_REPEATS",
    "MAX_CHILD_IMAGE_COUNT",
    "MAX_CHILD_IMAGE_DATA_URL_CHARS",
    "MAX_CHILD_ROUNDS",
    "MAX_IDENTICAL_CHILD_TOOL_REPEATS",
    "MAX_RESULT_CHARS",
    "MAX_TASK_CHARS",
    "MAX_TURN_HISTORY_EXCHANGES",
    "MCPToolBroker",
    "MCP_BROKER_TOOL",
    "MCP_BROKER_TOOL_NAMES",
    "ProviderRequestError",
    "STEERING_POLL_INTERVAL_SECONDS",
    "SUBAGENT_MODEL_MESSAGE",
    "SUBAGENT_THINKING",
    "SessionEventStore",
    "SubagentOutcome",
    "TEAM_TOOL_NAMES",
    "TOOL_CALL",
    "TOOL_RESULT",
    "TYPE_CHECKING",
    "UTC",
    "_CHILD_TOOL_ALIASES",
    "_effective_child_max_rounds",
    "_emit_child_activity",
    "_history_entries",
    "_name_list",
    "_normalize_child_tool_names",
    "_parent_allowed_tools",
    "_record_turn_exchange",
    "asyncio",
    "cast",
    "child_is_teammate",
    "child_tool_names",
    "contextlib",
    "dataclass",
    "datetime",
    "effective_delegation_depth",
    "effective_preset",
    "field",
    "generate_uuid7_with_fallback",
    "json",
    "logger",
    "logging",
    "plan_execution_batches",
    "redact_reasoning_text",
    "replace",
    "requires_connected_service_action",
    "requires_tool_execution",
    "supports_required_tool_choice",
    "time",
    "tool_filter_for_child",
    "uses_deepseek_reasoning_protocol",
    "uuid",
]
