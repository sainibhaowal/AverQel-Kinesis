"""DeepSpace's native tool package.

Every tool the agent can call is declared once, in the module that owns its
behaviour, and collected here.  The collection is what the registry reads to
build the provider-facing schemas, what the policy reads to decide whether a
call is allowed, and what the dispatcher reads to run the call.

The three views of a tool name are derived from the same declaration, so a
tool cannot be exposed to the model without a policy mode, and cannot have a
policy mode without a handler.
"""

from __future__ import annotations

import sys
from typing import Any

from app.deepspace.services.tools._base import (
    NativeToolSpec,
    ToolContext,
    ToolDefinition,
    ToolHandler,
    ToolMode,
    define_native_tool,
    object_property,
    tool_definition,
)
from app.deepspace.services.tools.coordination.ask_user import ASK_USER_QUESTION_TOOL
from app.deepspace.services.tools.coordination.compact import COMPACT_TOOLS
from app.deepspace.services.tools.coordination.delegation import DELEGATION_TOOLS
from app.deepspace.services.tools.coordination.goal import GOAL_TOOLS
from app.deepspace.services.tools.coordination.plan import PLAN_TOOLS
from app.deepspace.services.tools.coordination.ralph import RALPH_TOOLS
from app.deepspace.services.tools.coordination.team import TEAM_TOOLS
from app.deepspace.services.tools.coordination.todo import TODO_TOOLS
from app.deepspace.services.tools.discovery.discover import DISCOVER_TOOLS
from app.deepspace.services.tools.discovery.extension import EXTENSION_TOOLS
from app.deepspace.services.tools.discovery.hook import HOOK_TOOLS
from app.deepspace.services.tools.discovery.instructions import INSTRUCTIONS_TOOLS
from app.deepspace.services.tools.discovery.mcp_resource import MCP_RESOURCE_TOOLS
from app.deepspace.services.tools.discovery.references import REFERENCE_TOOLS
from app.deepspace.services.tools.discovery.runtime_discover import RUNTIME_DISCOVER_TOOLS
from app.deepspace.services.tools.discovery.session_query import SESSION_QUERY_TOOLS
from app.deepspace.services.tools.discovery.skill import SKILL_TOOLS
from app.deepspace.services.tools.discovery.spill import SPILL_TOOLS

# Replaced legacy universal handlers with the registered unified tools below.
from app.deepspace.services.tools.discovery.unified import UNIFIED_TOOLS
from app.deepspace.services.tools.execution.job_output import JOB_OUTPUT_TOOLS
from app.deepspace.services.tools.execution.jobs import JOBS_TOOLS
from app.deepspace.services.tools.execution.manage import MANAGE_TOOLS
from app.deepspace.services.tools.execution.ptc import RUN_CODE_TOOLS
from app.deepspace.services.tools.execution.schedule import SCHEDULE_TOOLS
from app.deepspace.services.tools.execution.workflow import WORKFLOW_TOOLS
from app.deepspace.services.tools.fs.analyze import ANALYZE_TOOLS
from app.deepspace.services.tools.fs.dependencies import DEPENDENCY_TOOLS
from app.deepspace.services.tools.fs.diff import DIFF_TOOLS
from app.deepspace.services.tools.fs.fs_search import FS_SEARCH_TOOLS
from app.deepspace.services.tools.fs.inspect import INSPECT_TOOLS
from app.deepspace.services.tools.fs.lsp import LSP_TOOLS
from app.deepspace.services.tools.fs.operations import FS_TOOLS
from app.deepspace.services.tools.fs.patch import PATCH_TOOLS
from app.deepspace.services.tools.fs.type_graph import TYPE_GRAPH_TOOLS
from app.deepspace.services.tools.fs.worktree import WORKTREE_TOOLS
from app.deepspace.services.tools.media.image import READ_IMAGE_TOOLS
from app.deepspace.services.tools.media.media_gen import MEDIA_GEN_TOOLS
from app.deepspace.services.tools.media.office import OFFICE_TOOLS
from app.deepspace.services.tools.media.present import PRESENT_TOOLS
from app.deepspace.services.tools.runtime.machine import MACHINE_TOOLS
from app.deepspace.services.tools.runtime.sandbox import SANDBOX_TOOLS
from app.deepspace.services.tools.runtime.shell import SHELL_TOOLS
from app.deepspace.services.tools.runtime.ssh import SSH_STREAM_TOOLS, SSH_TOOLS
from app.deepspace.services.tools.runtime.ssh_fs import SSH_FS_TOOLS
from app.deepspace.services.tools.runtime.ssh_terminal import SSH_TERMINAL_TOOLS
from app.deepspace.services.tools.runtime.terminal import (
    TERMINAL_JOB_TOOLS,
    TERMINAL_SIGNAL_TOOLS,
    TERMINAL_TOOLS,
    USER_TERMINAL_TOOLS,
)
from app.deepspace.services.tools.web_os.browser_automation import BROWSER_AUTOMATION_TOOLS
from app.deepspace.services.tools.web_os.computer_use import COMPUTER_USE_TOOLS
from app.deepspace.services.tools.web_os.desktop_os import DESKTOP_OS_TOOLS
from app.deepspace.services.tools.web_os.web import URL_READ_TOOL


def _plugin_tool_specs() -> list[NativeToolSpec]:
    """Return the tools the available plugins offer.

    A plugin that cannot be read is skipped, so a broken plugin never
    stops the product from starting.

    Returns:
        The specs.
    """
    from app.deepspace.services.plugins.core import plugin_registry, plugin_tool_specs

    try:
        manifests = plugin_registry().refresh()
    except Exception:  # noqa: BLE001 - a broken plugin must not stop the product
        return []
    return list(plugin_tool_specs(tuple(manifest.id for manifest in manifests)))


#: Every native tool this package owns, in a stable order.
NATIVE_TOOL_SPECS: list[NativeToolSpec] = [
    *UNIFIED_TOOLS,
    *FS_TOOLS,
    *FS_SEARCH_TOOLS,
    *PATCH_TOOLS,
    *MEDIA_GEN_TOOLS,
    URL_READ_TOOL,
    *SHELL_TOOLS,
    *DELEGATION_TOOLS,
    *JOBS_TOOLS,
    *WORKFLOW_TOOLS,
    *WORKTREE_TOOLS,
    *RALPH_TOOLS,
    *GOAL_TOOLS,
    *SKILL_TOOLS,
    *OFFICE_TOOLS,
    *SPILL_TOOLS,
    *RUN_CODE_TOOLS,
    *PLAN_TOOLS,
    *EXTENSION_TOOLS,
    *TERMINAL_TOOLS,
    *USER_TERMINAL_TOOLS,
    *DIFF_TOOLS,
    *SSH_TOOLS,
    *HOOK_TOOLS,
    *TYPE_GRAPH_TOOLS,
    *SCHEDULE_TOOLS,
    *JOB_OUTPUT_TOOLS,
    *READ_IMAGE_TOOLS,
    *PRESENT_TOOLS,
    *MANAGE_TOOLS,
    *INSPECT_TOOLS,
    *DEPENDENCY_TOOLS,
    *SESSION_QUERY_TOOLS,
    *TERMINAL_SIGNAL_TOOLS,
    *TERMINAL_JOB_TOOLS,
    *MCP_RESOURCE_TOOLS,
    *TEAM_TOOLS,
    *RUNTIME_DISCOVER_TOOLS,
    *SSH_FS_TOOLS,
    *SSH_TERMINAL_TOOLS,
    *SSH_STREAM_TOOLS,
    *INSTRUCTIONS_TOOLS,
    *LSP_TOOLS,
    *REFERENCE_TOOLS,
    *COMPACT_TOOLS,
    *BROWSER_AUTOMATION_TOOLS,
    *COMPUTER_USE_TOOLS,
    *DESKTOP_OS_TOOLS,
    *MACHINE_TOOLS,
    # Migrated from chat_service.py - unified registry
    ASK_USER_QUESTION_TOOL,
    *TODO_TOOLS,
    *ANALYZE_TOOLS,
    *SANDBOX_TOOLS,
    *DISCOVER_TOOLS,
]

#: The tools the available plugins offer.
#:
#: A plugin's tool is a native tool for the registry, the policy, and the
#: dispatcher, so it is declared and validated exactly like a built-in one.
#: Whether a conversation may call one is the conversation's own decision,
#: which the runtime policy applies.
PLUGIN_TOOL_SPECS: list[NativeToolSpec] = _plugin_tool_specs()

NATIVE_TOOL_SPECS = [*NATIVE_TOOL_SPECS, *PLUGIN_TOOL_SPECS]

#: The provider-facing definitions of every tool this package owns.
NATIVE_TOOL_DEFINITIONS: list[ToolDefinition] = [spec.definition for spec in NATIVE_TOOL_SPECS]

#: The typed argument model of every tool this package owns.
NATIVE_TOOL_ARGUMENT_MODELS: dict[str, type] = {
    spec.name: spec.arguments_model for spec in NATIVE_TOOL_SPECS
}

#: The execution mode of every tool this package owns.
NATIVE_TOOL_MODES: dict[str, ToolMode] = {spec.name: spec.mode for spec in NATIVE_TOOL_SPECS}

#: The native tools whose handlers may safely run concurrently in parallel batches.
NATIVE_CONCURRENCY_SAFE_TOOLS: frozenset[str] = frozenset(
    spec.name for spec in NATIVE_TOOL_SPECS if spec.concurrency_safe
)

#: The deadline each tool declares for itself, in seconds.  A tool that
#: declares one runs under that budget instead of the deployment's default.
NATIVE_TOOL_DEADLINES: dict[str, float] = {
    spec.name: float(spec.deadline_seconds)
    for spec in NATIVE_TOOL_SPECS
    if spec.deadline_seconds is not None
}

#: The handler of every tool this package owns.
NATIVE_TOOL_HANDLERS: dict[str, ToolHandler] = {
    spec.name: spec.handler for spec in NATIVE_TOOL_SPECS
}

#: The tools a deployment offers only when a setting allows them.
#: The names are still registered, so the registry and the policy stay in
#: step, but the chat runtime keeps them out of the catalog it offers.
SETTINGS_GATED_TOOLS: dict[str, str] = {
    "bash": "deepspace_shell_enabled",
    "pwsh": "deepspace_shell_enabled",
    "sandbox_execute": "deepspace_sandbox_enabled",
    "terminal_open": "deepspace_terminal_enabled",
    "terminal_read": "deepspace_terminal_enabled",
    "terminal_write": "deepspace_terminal_enabled",
    "terminal_signal": "deepspace_terminal_enabled",
    "terminal_close": "deepspace_terminal_enabled",
    "terminal_list": "deepspace_terminal_enabled",
    "terminal_job": "deepspace_terminal_enabled",
    "user_terminal_list": "deepspace_terminal_enabled",
    "user_terminal_read": "deepspace_terminal_enabled",
    "office_process": "deepspace_bundled_office_enabled",
    # The remote runtime: the file, terminal, and streaming tools on a
    # reviewed remote host.
    "ssh_fs_read": "deepspace_ssh_runtime_enabled",
    "ssh_fs_read_range": "deepspace_ssh_runtime_enabled",
    "ssh_fs_read_text": "deepspace_ssh_runtime_enabled",
    "ssh_fs_stat": "deepspace_ssh_runtime_enabled",
    "ssh_fs_write": "deepspace_ssh_runtime_enabled",
    "ssh_fs_write_bytes": "deepspace_ssh_runtime_enabled",
    "ssh_fs_list": "deepspace_ssh_runtime_enabled",
    "ssh_fs_delete": "deepspace_ssh_runtime_enabled",
    "ssh_fs_move": "deepspace_ssh_runtime_enabled",
    "ssh_fs_edit": "deepspace_ssh_runtime_enabled",
    "ssh_fs_patch": "deepspace_ssh_runtime_enabled",
    "ssh_terminal_open": "deepspace_ssh_runtime_enabled",
    "ssh_terminal_read": "deepspace_ssh_runtime_enabled",
    "ssh_terminal_write": "deepspace_ssh_runtime_enabled",
    "ssh_terminal_signal": "deepspace_ssh_runtime_enabled",
    "ssh_terminal_close": "deepspace_ssh_runtime_enabled",
    "ssh_stream_read": "deepspace_ssh_runtime_enabled",
    "ssh_stream_close": "deepspace_ssh_runtime_enabled",
}
SETTINGS_GATED_TOOLS.update(
    {spec.name: "deepspace_browser_automation_enabled" for spec in BROWSER_AUTOMATION_TOOLS}
)
SETTINGS_GATED_TOOLS.update(
    {spec.name: "deepspace_computer_use_enabled" for spec in COMPUTER_USE_TOOLS}
)
SETTINGS_GATED_TOOLS.update(
    {spec.name: "deepspace_desktop_tools_enabled" for spec in DESKTOP_OS_TOOLS}
)
SETTINGS_GATED_TOOLS.update(
    {
        "sandbox_execute": "deepspace_sandbox_enabled",
    }
)


def _runtime_capability_reason(name: str, settings: Any) -> str | None:
    """Report missing runtime prerequisites for optional automation tools."""
    if name == "sandbox_execute":
        if str(getattr(settings, "deepspace_sandbox_url", "") or "").strip():
            return None
        from app.deepspace.services.sandbox.sandbox_backend import sandbox_status

        status = sandbox_status(settings)
        if not status["available"] or status["enforcement"] != "full":
            return "Local execution requires a full OS sandbox (bubblewrap on Linux or sandbox-exec on macOS)."
        if sys.platform.startswith("linux"):
            import shutil

            if not shutil.which("prlimit"):
                return "Local Linux execution requires util-linux prlimit for process, memory, CPU, and file-size limits."
        return None
    if name.startswith("browser_"):
        from app.deepspace.services.tools.web_os.browser_automation import (
            browser_automation_unavailable_reason,
        )

        return browser_automation_unavailable_reason(settings)
    if name.startswith("computer_"):
        from app.deepspace.services.tools.web_os.computer_use import computer_use_unavailable_reason

        return computer_use_unavailable_reason(settings, name)
    return None


def unavailable_tool_names(settings: Any) -> set[str]:
    """List the tools this deployment does not offer.

    Args:
        settings: The deployment settings in force.

    Returns:
        The names of the tools that are registered but not offered.
    """
    unavailable = {
        name
        for name, setting_name in SETTINGS_GATED_TOOLS.items()
        if not bool(getattr(settings, setting_name, True))
    }
    unavailable.update(
        name
        for name in NATIVE_TOOL_HANDLERS
        if name.startswith(("browser_", "computer_"))
        and _runtime_capability_reason(name, settings) is not None
    )
    return unavailable


async def dispatch_native_tool(
    name: str, arguments: dict[str, Any], context: ToolContext
) -> dict[str, Any] | None:
    """Run one native tool this package owns.

    Args:
        name: The tool name the model called.
        arguments: The validated arguments.
        context: The calling request's tool context.

    Returns:
        The tool's result, or None when this package does not own the name.
        A None result lets the caller's existing tool chain continue.
    """
    handler = NATIVE_TOOL_HANDLERS.get(name)
    if handler is None:
        return None
    setting_name = SETTINGS_GATED_TOOLS.get(name)
    if setting_name is not None and not bool(getattr(context.settings, setting_name, True)):
        return {
            "status": "unavailable",
            "error_code": "FEATURE_DISABLED",
            "message": f"The {name} tool is disabled by the deployment setting {setting_name}.",
        }
    capability_reason = _runtime_capability_reason(name, context.settings)
    if capability_reason:
        return {
            "status": "unavailable",
            "error_code": "FEATURE_UNAVAILABLE",
            "message": capability_reason,
        }
    result = await handler(arguments, context)
    if name == "fs_read" and result is not None and result.get("error_code") == "NOT_FOUND":
        return {
            "status": "not_found",
            "path": result.get("path"),
            "message": result.get("message"),
        }
    return result


__all__ = [
    "DELEGATION_TOOLS",
    "DIFF_TOOLS",
    "EXTENSION_TOOLS",
    "FS_SEARCH_TOOLS",
    "FS_TOOLS",
    "GOAL_TOOLS",
    "JOBS_TOOLS",
    "NATIVE_TOOL_ARGUMENT_MODELS",
    "NATIVE_TOOL_DEADLINES",
    "NATIVE_TOOL_DEFINITIONS",
    "NATIVE_TOOL_HANDLERS",
    "NATIVE_TOOL_MODES",
    "NATIVE_TOOL_SPECS",
    "DEPENDENCY_TOOLS",
    "INSPECT_TOOLS",
    "INSTRUCTIONS_TOOLS",
    "LSP_TOOLS",
    "REFERENCE_TOOLS",
    "COMPACT_TOOLS",
    "MANAGE_TOOLS",
    "MCP_RESOURCE_TOOLS",
    "PLAN_TOOLS",
    "PRESENT_TOOLS",
    "RALPH_TOOLS",
    "RUN_CODE_TOOLS",
    "SETTINGS_GATED_TOOLS",
    "RUNTIME_DISCOVER_TOOLS",
    "SESSION_QUERY_TOOLS",
    "SHELL_TOOLS",
    "READ_IMAGE_TOOLS",
    "SCHEDULE_TOOLS",
    "SKILL_TOOLS",
    "HOOK_TOOLS",
    "SSH_FS_TOOLS",
    "SSH_STREAM_TOOLS",
    "SSH_TERMINAL_TOOLS",
    "SSH_TOOLS",
    "SPILL_TOOLS",
    "TEAM_TOOLS",
    "TERMINAL_JOB_TOOLS",
    "TERMINAL_SIGNAL_TOOLS",
    "TERMINAL_TOOLS",
    "USER_TERMINAL_TOOLS",
    "TYPE_GRAPH_TOOLS",
    "BROWSER_AUTOMATION_TOOLS",
    "COMPUTER_USE_TOOLS",
    "ASK_USER_TOOLS",
    "TODO_TOOLS",
    "ANALYZE_TOOLS",
    "SANDBOX_TOOLS",
    "DISCOVER_TOOLS",
    "WORKFLOW_TOOLS",
    "NativeToolSpec",
    "ToolContext",
    "ToolDefinition",
    "ToolHandler",
    "ToolMode",
    "define_native_tool",
    "dispatch_native_tool",
    "tool_definition",
    "unavailable_tool_names",
    "object_property",
]
