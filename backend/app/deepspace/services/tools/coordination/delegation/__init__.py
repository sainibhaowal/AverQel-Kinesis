"""DeepSpace delegation coordination tools package (façade preserving exact public API)."""

from __future__ import annotations

from . import (
    lifecycle,  # noqa: F401
    messaging,  # noqa: F401
)
from .lifecycle import (
    _get_agent,
    _interrupt_agent,
    _list_agents,
    _start_child,
    _subagent,
    _subagent_fork,
)  # noqa: F401
from .messaging import (
    _pending_messages,
    _send_message,
    _store_pending_messages,
)  # noqa: F401
from .shared import (
    CHILD_STATUS_COMPLETED,
    DEFAULT_MAX_CHILDREN,
    DELEGATION_PROGRESS_EVENT_TYPES,
    GET_AGENT_DESCRIPTION,
    INTERRUPT_AGENT_DESCRIPTION,
    LIST_AGENTS_DESCRIPTION,
    MAX_CHILD_TURNS,
    MAX_PENDING_MESSAGES,
    SEND_MESSAGE_DESCRIPTION,
    SUBAGENT_DESCRIPTION,
    SUBAGENT_DESCRIPTOR,
    SUBAGENT_END,
    SUBAGENT_FORK_DESCRIPTION,
    SUBAGENT_PRESET,
    SUBAGENT_RESULT,
    SUBAGENT_SPAWN,
    SUBAGENT_START,
    TOOL_CALL,
    TOOL_RESULT,
    ActivationObserver,
    Any,
    DeepSpaceSessionEvent,
    DeepSpaceSubagentRun,
    DeepSpaceWorkspaceFile,
    Field,
    GetAgentArguments,
    InterruptAgentArguments,
    LifecycleResult,
    ListAgentsArguments,
    Literal,
    NativeToolSpec,
    ProviderResult,
    SendMessageArguments,
    SessionEventStore,
    SubagentArguments,
    SubagentForkArguments,
    SubagentRunEndInfo,
    SubagentRunInfo,
    SubagentRunSpec,
    ToolArguments,
    ToolContext,
    _activation_observer,
    _agent_snapshot,
    _child_count,
    _delegation_skill_scope,
    _dispatch_child_turn,
    _inherited_history,
    _load_child,
    _load_child_snapshot,
    _max_children,
    _max_depth,
    _parse_agent_id,
    _recent_child_activity,
    _record_delegation_event,
    _record_skill_scope,
    array_property,
    asyncio,
    boolean_property,
    build_child_descriptor,
    child_reported_status,
    child_tool_names,
    create_activation_observer,
    create_lifecycle_emitter,
    define_native_tool,
    effective_delegation_depth,
    func,
    get_provider,
    integer_property,
    logger,
    logging,
    managed_db_session,
    new_child_record,
    require_db,
    select,
    set_db_tenant_context,
    string_property,
    time,
    update,
    uuid,
)  # noqa: F401  # noqa: F401

DELEGATION_TOOLS: list[NativeToolSpec] = [
    define_native_tool(
        name="subagent",
        description=SUBAGENT_DESCRIPTION,
        properties={
            "description": string_property(
                "A short label naming what the child is for.", min_length=1, max_length=255
            ),
            "task": string_property(
                "The complete task the child should carry out.",
                min_length=1,
                max_length=20_000,
            ),
            "mode": string_property(
                "Whether the child ends with its task (one-shot) or stays available "
                "for further messages (continuable, the default).",
                enum=["one-shot", "continuable"],
            ),
            "provider": string_property(
                "The provider route the child runs under. Omit to inherit this agent's route.",
                min_length=1,
                max_length=100,
            ),
            "model": string_property(
                "The model the child runs under. Omit to inherit this agent's model.",
                min_length=1,
                max_length=200,
            ),
            "persona": string_property(
                "A persona that shapes how the child works.", max_length=4_000
            ),
            "agent_preset": string_property(
                "Optional narrower DeepSpace preset for this child. Parent and deployment "
                "security limits still apply.",
                min_length=1,
                max_length=100,
            ),
            "backend": string_property(
                "Optional configured runtime: in-process (default), ACP, Claude Code, Codex, "
                "DSH SDK, or KineSis SDK. External runtimes support one-shot children only.",
                enum=[
                    "in-process",
                    "in-process-inline",
                    "acp",
                    "claude-code",
                    "codex",
                    "dsh-sdk",
                    "kinesis-sdk",
                ],
            ),
            "tool_allow": array_property(
                "Optional tool allowlist. Omit to grant the child the full parent toolset automatically.",
                max_items=64,
            ),
            "tool_deny": array_property("The tools the child may not use.", max_items=64),
            "skill_allow": array_property(
                "The only skills the child may see. Omit to inherit this agent's skills.",
                max_items=64,
            ),
            "skill_deny": array_property("The skills the child may not see.", max_items=64),
            "workspace": string_property(
                "Workspace isolation mode: 'inherit' uses the parent workspace; 'worktree' creates an isolated git worktree.",
                enum=["inherit", "worktree"],
            ),
        },
        required=["description", "task"],
        arguments_model=SubagentArguments,
        mode="write",
        concurrency_safe=True,
        handler=_subagent,
    ),
    define_native_tool(
        name="subagent_fork",
        description=SUBAGENT_FORK_DESCRIPTION,
        properties={
            "description": string_property(
                "A short label naming what the child is for.", min_length=1, max_length=255
            ),
            "task": string_property(
                "The complete task the child should carry out.",
                min_length=1,
                max_length=20_000,
            ),
            "provider": string_property(
                "The provider route the child runs under. Omit to inherit this agent's route.",
                min_length=1,
                max_length=100,
            ),
            "model": string_property(
                "The model the child runs under. Omit to inherit this agent's model.",
                min_length=1,
                max_length=200,
            ),
            "persona": string_property(
                "A persona that shapes how the child works.", max_length=4_000
            ),
            "agent_preset": string_property(
                "Optional narrower DeepSpace preset for this child. Parent and deployment "
                "security limits still apply.",
                min_length=1,
                max_length=100,
            ),
            "backend": string_property(
                "Optional configured runtime: in-process (default), ACP, Claude Code, Codex, "
                "DSH SDK, or KineSis SDK. External forked children run once.",
                enum=[
                    "in-process",
                    "in-process-inline",
                    "acp",
                    "claude-code",
                    "codex",
                    "dsh-sdk",
                    "kinesis-sdk",
                ],
            ),
            "tool_allow": array_property(
                "Optional tool allowlist. Omit to grant the child the full parent toolset automatically.",
                max_items=64,
            ),
            "tool_deny": array_property("The tools the child may not use.", max_items=64),
            "skill_allow": array_property(
                "The only skills the child may see. Omit to inherit this agent's skills.",
                max_items=64,
            ),
            "skill_deny": array_property("The skills the child may not see.", max_items=64),
            "history_messages": integer_property(
                "How many recent messages the child inherits.", minimum=0, maximum=40
            ),
        },
        required=["description", "task"],
        arguments_model=SubagentForkArguments,
        mode="write",
        concurrency_safe=True,
        handler=_subagent_fork,
    ),
    define_native_tool(
        name="send_message",
        description=SEND_MESSAGE_DESCRIPTION,
        properties={
            "agent_id": string_property(
                "The id of the child agent to message.", min_length=1, max_length=64
            ),
            "message": string_property("The message to deliver.", min_length=1, max_length=20_000),
            "attachment_file_ids": array_property(
                "Optional image file IDs already attached to this conversation.", max_items=10
            ),
        },
        required=["agent_id", "message"],
        arguments_model=SendMessageArguments,
        mode="write",
        handler=_send_message,
    ),
    define_native_tool(
        name="list_agents",
        description=LIST_AGENTS_DESCRIPTION,
        properties={
            "include_completed": boolean_property(
                "Include children whose last turn already completed."
            )
        },
        arguments_model=ListAgentsArguments,
        mode="read",
        handler=_list_agents,
    ),
    define_native_tool(
        name="get_agent",
        description=GET_AGENT_DESCRIPTION,
        properties={
            "agent_id": string_property(
                "The child agent id returned by list_agents.", min_length=1, max_length=64
            ),
            "wait_timeout_seconds": integer_property(
                "Optional bounded wait for queued/running work; 0 returns immediately.",
                minimum=0,
                maximum=90,
            ),
        },
        required=["agent_id"],
        arguments_model=GetAgentArguments,
        mode="read",
        handler=_get_agent,
    ),
]

__all__ = [
    "DELEGATION_TOOLS",
    "GetAgentArguments",
    "InterruptAgentArguments",
    "ListAgentsArguments",
    "SendMessageArguments",
    "SubagentArguments",
    "SubagentForkArguments",
    "child_tool_names",
]
