"""The plugin system for DeepSpace.

A plugin is a unit of agentic behaviour the deployment can add without
changing the product: a set of tools the model may call, guidance the model
reads, and a policy the calls run under.  The product's own behaviour stays
in the product; a plugin never replaces it, it adds to it.

A plugin declares itself in a manifest.  Four sources are read:

* the built-in plugins that ship with the product,
* the deployment's own plugin directory,
* an installed Python package that declares a ``deepspace.plugins`` entry
  point,
* the conversation's own workspace, at
  ``<workspace>/.deepspace/plugins/<name>/deepspace-plugin.json``.

A plugin found in a workspace is offered to that conversation only.  The
other three sources are process-wide, so the registry holds them.

A manifest is data, never code, and it is validated before the product
reads a single field of it.  A plugin that carries behaviour points at a
handler in three ways:

* a Python handler, ``module:function``, imported and called with the same
  arguments a native tool handler receives,
  * a command that speaks JSON-RPC over stdio, which is how a vendor plugin
    written in another language joins the product.  An AverQel plugin uses this
  shape, and
* an executable handler that runs inside the conversation's workspace: a
  Python module the workspace holds, named by ``handler_module``, or a
  command line, named by ``handler_kind`` ``command``.

An executable handler is how the agent extends itself.  The module is
imported from the workspace and never from an installed package, and a
module path that leaves the workspace is refused.  A command handler runs
in the workspace with the reduced environment the plugin system uses, so it
never sees a deployment secret, and it is bound by a timeout.

The deployment's policy always wins.  The setting
``deepspace_plugin_code_enabled`` refuses extension code outright: a
plugin the workspace holds, and a command handler, do not run when the
deployment says so.

Whether a plugin is on is a per-conversation state, recorded in the typed
session log as a ``plugins/enabled`` event, so it survives a restart by
replay and cannot be changed out of band.  The deployment's policy always
wins: a plugin that the deployment disabled cannot be switched on from a
conversation, and a plugin's own deny list always wins over its allow list.
The registry also holds the deployment's own choices, the plugins it
disabled and the plugins it removed, and both survive a reload.
"""

from __future__ import annotations

import contextlib
import hashlib
import importlib
import importlib.metadata
import importlib.util
import json
import os
import shutil
import signal
import subprocess
import sys
import uuid
from collections.abc import Mapping
from dataclasses import dataclass, field
from pathlib import Path
from types import ModuleType
from typing import Any, Literal

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.deepspace.models.conversations.session_event import DeepSpaceSessionEvent
from app.deepspace.services.sessions.session_events import SessionEventStore
from app.deepspace.services.workspace.core.workspace_root import (
    WorkspacePathError,
    resolve_within_root,
    workspace_root_for,
)

PLUGINS_ENABLED = "plugins/enabled"


PLUGIN_ENTRY_POINT_GROUP = "deepspace.plugins"


MANIFEST_FILE_NAME = "deepspace-plugin.json"


WORKSPACE_PLUGIN_DIRECTORY = ".deepspace/plugins"


PLUGIN_TOOL_MODES = ("read", "write", "interactive")


PLUGIN_HANDLER_KINDS = ("python", "command")


MAX_MANIFEST_BYTES = 256_000


PLUGIN_CALL_TIMEOUT_SECONDS = 60.0


MAX_PLUGIN_COMMAND_TIMEOUT_SECONDS = 300.0


CORE_RUNTIME_COMPONENTS: tuple[tuple[str, str, str], ...] = (
    (
        "agent-loop",
        "Agent loop",
        "Runs model rounds, tool calls, policy checks, and turn completion.",
    ),
    (
        "session-log",
        "Session log",
        "Records typed conversation, tool, policy, and runtime events.",
    ),
    (
        "tool-policy",
        "Tool policy",
        "Applies preset, deployment, approval, and per-conversation tool rules.",
    ),
    (
        "sandbox",
        "Sandbox and permissions",
        "Controls filesystem, shell, network, and extension execution access.",
    ),
    (
        "presets",
        "Presets and agent modes",
        "Resolves Standard, PTC, Minimal, Creator, and Custom settings.",
    ),
    (
        "workers",
        "Workers and queue",
        "Runs queued turns, delegated work, schedules, and other background jobs.",
    ),
    (
        "mcp-bridge",
        "MCP bridge",
        "Applies conversation policy while connected MCP servers provide tools and resources.",
    ),
    (
        "plugin-registry",
        "Plugin registry",
        "Discovers, validates, and scopes optional DeepSpace extensions.",
    ),
    (
        "desktop-os",
        "Desktop OS bridge",
        "Captures active monitor screenshots, reads/writes clipboard, launches apps/URLs, and lists open windows.",
    ),
)


_NATIVE_TOOL_CATEGORY_RULES: tuple[tuple[str, str, tuple[str, ...]], ...] = (
    ("desktop_os", "Desktop OS", ("desktop_",)),
    (
        "files_search",
        "Files & Search",
        ("fs_", "patch", "workspace_diff", "office_"),
    ),
    (
        "terminal_shell",
        "Terminal & Shell",
        ("terminal_", "user_terminal_", "shell_", "sandbox_", "job_"),
    ),
    ("browser_web", "Browser & Web", ("browser_", "web_", "url_")),
    ("computer_use", "Computer Use", ("computer_",)),
    (
        "code_analysis",
        "Code & Intelligence",
        ("type_graph_", "averqel_inspect_", "worktree_", "load_workspace_dependencies"),
    ),
    (
        "agents_workflow",
        "Agents & Workflow",
        (
            "delegate_",
            "spawn_",
            "wait_",
            "team_",
            "workflow_",
            "ralph_",
            "goal_",
            "plan_",
            "todo_",
            "schedule_",
        ),
    ),
    ("media_vision", "Media & Vision", ("image_", "read_image", "media_", "generate_")),
    (
        "mcp_extensions",
        "MCP & Extensions",
        ("mcp_", "read_mcp_", "list_mcp_", "plugin_", "extension_", "skill_", "hook_"),
    ),
    (
        "session_runtime",
        "Session & Runtime",
        ("session_", "spill_", "compact_", "ssh_", "instructions_"),
    ),
)


_EXACT_TOOL_CATEGORIES: dict[str, tuple[str, str]] = {
    "read": ("files_search", "Files & Search"),
    "write": ("files_search", "Files & Search"),
    "edit": ("files_search", "Files & Search"),
    "delete": ("files_search", "Files & Search"),
    "find": ("files_search", "Files & Search"),
    "grep": ("files_search", "Files & Search"),
    "glob": ("files_search", "Files & Search"),
    "bash": ("terminal_shell", "Terminal & Shell"),
    "pwsh": ("terminal_shell", "Terminal & Shell"),
    "lsp": ("code_analysis", "Code & Intelligence"),
    "analyze": ("code_analysis", "Code & Intelligence"),
    "run_code": ("code_analysis", "Code & Intelligence"),
    "list_agents": ("agents_workflow", "Agents & Workflow"),
    "list_subagent_models": ("agents_workflow", "Agents & Workflow"),
    "ask_user": ("agents_workflow", "Agents & Workflow"),
    "present": ("agents_workflow", "Agents & Workflow"),
    "runtime_discover": ("session_runtime", "Session & Runtime"),
    "discover_tools": ("session_runtime", "Session & Runtime"),
    "get_tool_result": ("session_runtime", "Session & Runtime"),
    "file_reference": ("session_runtime", "Session & Runtime"),
}


def categorize_native_tool(name: str) -> tuple[str, str]:
    """Return ``(category_id, category_label)`` for one DeepSpace native tool."""
    exact = _EXACT_TOOL_CATEGORIES.get(name)
    if exact is not None:
        return exact
    for category_id, label, prefixes in _NATIVE_TOOL_CATEGORY_RULES:
        if any(name.startswith(prefix) for prefix in prefixes):
            return category_id, label
    return "session_runtime", "Session & Runtime"


def _require_mapping(value: object, *, field_name: str) -> dict[str, Any]:
    """Return one manifest field as a mapping.

    Args:
        value: The field's value.
        field_name: The field's name, for the error message.

    Returns:
        The mapping.

    Raises:
        PluginError: When the field is not a mapping.
    """
    if value is None:
        return {}
    if not isinstance(value, dict):
        raise PluginError(f"The plugin manifest field {field_name!r} must be an object.")
    return value


def _require_string(value: object, *, field_name: str) -> str:
    """Return one manifest field as a string.

    Args:
        value: The field's value.
        field_name: The field's name, for the error message.

    Returns:
        The string, empty when the field is absent.

    Raises:
        PluginError: When the field is not a string.
    """
    if value is None:
        return ""
    if not isinstance(value, str):
        raise PluginError(f"The plugin manifest field {field_name!r} must be a string.")
    return value.strip()


def _require_string_list(value: object, *, field_name: str) -> tuple[str, ...]:
    """Return one manifest field as a list of strings.

    Args:
        value: The field's value.
        field_name: The field's name, for the error message.

    Returns:
        The strings, empty when the field is absent.

    Raises:
        PluginError: When the field is not a list of strings.
    """
    if value is None:
        return ()
    if not isinstance(value, list) or not all(isinstance(item, str) for item in value):
        raise PluginError(f"The plugin manifest field {field_name!r} must be a list of strings.")
    return tuple(item.strip() for item in value if item.strip())


def _workspace_module_path(raw: str) -> str:
    """Normalize the workspace file that holds a plugin's handler.

    The path is relative to the workspace root.  A path that is absolute,
    or that walks out of the workspace, is refused here, before the file is
    ever looked for.

    Args:
        raw: The path the manifest declared.

    Returns:
        The normalized POSIX-style relative path.

    Raises:
        PluginError: When the path leaves the workspace.
    """
    text = str(raw or "").strip().replace("\\", "/")
    if not text:
        raise PluginError("A plugin handler_module needs a file name.")
    if text.startswith("/"):
        raise PluginError("A plugin handler_module is a path inside the workspace.")
    segments = [segment for segment in text.split("/") if segment not in {"", "."}]
    if not segments:
        raise PluginError("A plugin handler_module needs a file name.")
    if any(segment == ".." for segment in segments):
        raise PluginError("A plugin handler_module may not leave the workspace.")
    return "/".join(segments)


def _handler_timeout(value: object) -> float:
    """Read the timeout one manifest gives its handler.

    Args:
        value: The manifest's field.

    Returns:
        The timeout in seconds.

    Raises:
        PluginError: When the field is not a usable timeout.
    """
    if value is None:
        return PLUGIN_CALL_TIMEOUT_SECONDS
    if isinstance(value, bool) or not isinstance(value, int | float):
        raise PluginError("The plugin manifest field 'handler_timeout_seconds' must be a number.")
    timeout = float(value)
    if timeout <= 0 or timeout > MAX_PLUGIN_COMMAND_TIMEOUT_SECONDS:
        raise PluginError(
            "The plugin manifest field 'handler_timeout_seconds' must be between 0 and "
            f"{MAX_PLUGIN_COMMAND_TIMEOUT_SECONDS:g} seconds."
        )
    return timeout


def parse_manifest(
    raw: object,
    *,
    source: Literal["builtin", "deployment", "package", "workspace"],
    path: str | None = None,
) -> PluginManifest:
    """Parse and validate one plugin manifest.

    Args:
        raw: The manifest's decoded content.
        source: Where the manifest came from.
        path: The manifest's path, when it has one.

    Returns:
        The validated manifest.

    Raises:
        PluginError: When the manifest is not usable.
    """
    manifest = _require_mapping(raw, field_name="manifest")
    plugin_id = _require_string(manifest.get("id"), field_name="id")
    if not plugin_id:
        raise PluginError("A plugin manifest needs an id.")
    if not all(character.isalnum() or character in "-_." for character in plugin_id):
        raise PluginError(
            "A plugin id may only hold letters, digits, dashes, underscores and dots."
        )
    name = _require_string(manifest.get("name"), field_name="name") or plugin_id

    tools: list[PluginTool] = []
    raw_tools = manifest.get("tools")
    if raw_tools is not None:
        if not isinstance(raw_tools, list):
            raise PluginError("The plugin manifest field 'tools' must be a list.")
        for entry in raw_tools:
            tool_map = _require_mapping(entry, field_name="tools[]")
            tool_name = _require_string(tool_map.get("name"), field_name="tools[].name")
            if not tool_name:
                raise PluginError("A plugin tool needs a name.")
            mode = _require_string(tool_map.get("mode"), field_name="tools[].mode") or "read"
            if mode not in PLUGIN_TOOL_MODES:
                raise PluginError(
                    f"A plugin tool mode must be read, write, or interactive, not {mode!r}."
                )
            parameters = _require_mapping(
                tool_map.get("parameters"), field_name="tools[].parameters"
            )
            tools.append(
                PluginTool(
                    name=tool_name,
                    description=_require_string(
                        tool_map.get("description"), field_name="tools[].description"
                    ),
                    parameters=parameters,
                    mode=mode,  # type: ignore[arg-type]
                )
            )

    command: tuple[str, ...] = ()
    raw_command = manifest.get("command")
    if raw_command is not None:
        if not isinstance(raw_command, list) or not all(
            isinstance(item, str) for item in raw_command
        ):
            raise PluginError("The plugin manifest field 'command' must be a list of strings.")
        command = tuple(item for item in raw_command if item)

    handler = _require_string(manifest.get("handler"), field_name="handler") or None
    handler_module = (
        _require_string(manifest.get("handler_module"), field_name="handler_module") or None
    )
    handler_kind = (
        _require_string(manifest.get("handler_kind"), field_name="handler_kind") or "python"
    )
    if handler_kind not in PLUGIN_HANDLER_KINDS:
        raise PluginError(f"A plugin handler kind must be python or command, not {handler_kind!r}.")
    if handler_module is not None:
        handler_module = _workspace_module_path(handler_module)
        if not handler:
            raise PluginError(
                "A plugin with a handler_module needs a handler, written as 'module:function'."
            )
        module_name, separator, attribute = handler.partition(":")
        if not separator:
            attribute = handler
            module_name = ""
        if not attribute.strip():
            raise PluginError("A plugin handler must name the function it calls.")
        if module_name and module_name != Path(handler_module).stem:
            raise PluginError("A plugin handler_module and its handler must name the same module.")
    if handler_kind == "command" and not handler:
        raise PluginError("A command handler needs the command line it runs.")
    if not handler and not command:
        # A plugin with no behaviour is a valid manifest: it contributes
        # guidance and policy only.
        handler = None

    return PluginManifest(
        id=plugin_id,
        name=name,
        version=_require_string(manifest.get("version"), field_name="version") or "0.0.0",
        description=_require_string(manifest.get("description"), field_name="description"),
        source=source,
        path=path,
        tools=tuple(tools),
        guidance=_require_string(manifest.get("guidance"), field_name="guidance"),
        allow_tools=_require_string_list(manifest.get("allow_tools"), field_name="allow_tools"),
        deny_tools=_require_string_list(manifest.get("deny_tools"), field_name="deny_tools"),
        handler=handler,
        handler_module=handler_module,
        handler_kind=handler_kind,  # type: ignore[arg-type]
        handler_timeout_seconds=_handler_timeout(manifest.get("handler_timeout_seconds")),
        command=command,
        settings=_require_mapping(manifest.get("settings"), field_name="settings"),
        enabled_by_default=bool(manifest.get("enabled_by_default")),
    )


def read_manifest_file(
    path: Path, *, source: Literal["builtin", "deployment", "package", "workspace"]
) -> PluginManifest:
    """Read and validate one manifest file.

    Args:
        path: The manifest's path.
        source: Where the manifest came from.

    Returns:
        The validated manifest.

    Raises:
        PluginError: When the manifest cannot be read or is not usable.
    """
    try:
        size = path.stat().st_size
    except OSError as exc:
        raise PluginError(f"The plugin manifest {str(path)!r} could not be read.") from exc
    if size > MAX_MANIFEST_BYTES:
        raise PluginError(f"The plugin manifest {str(path)!r} is too large to read.")
    try:
        raw = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise PluginError(f"The plugin manifest {str(path)!r} is not valid JSON.") from exc
    return parse_manifest(raw, source=source, path=str(path))


_HANDLER_RUNNER = """
import importlib.util
import inspect
import json
import sys

path, attribute = sys.argv[1], sys.argv[2]
spec = importlib.util.spec_from_file_location("deepspace_extension_handler", path)
if spec is None or spec.loader is None:
    raise SystemExit("the handler module could not be loaded")
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)
target = getattr(module, attribute, None)
if target is None or not callable(target):
    raise SystemExit("the handler is not callable")
class _Context(dict):
    # The call's context: a mapping that also answers to attribute names.
    def __getattr__(self, name):
        try:
            return self[name]
        except KeyError:
            raise AttributeError(name) from None


payload = json.loads(sys.stdin.read() or "{}")
arguments = payload.get("arguments", payload)
context = _Context(payload.get("context") or {})
try:
    takes = len(inspect.signature(target).parameters)
except (TypeError, ValueError):
    takes = 1
if takes >= 2:
    result = target(arguments, context)
else:
    result = target(arguments)
sys.stdout.write(json.dumps({"result": result}, default=str))
"""


from .manifest import PluginError, PluginManifest, PluginTool  # noqa: E402,F401

__all__ = [
    "Any",
    "CORE_RUNTIME_COMPONENTS",
    "DeepSpaceSessionEvent",
    "Literal",
    "MANIFEST_FILE_NAME",
    "MAX_MANIFEST_BYTES",
    "MAX_PLUGIN_COMMAND_TIMEOUT_SECONDS",
    "Mapping",
    "ModuleType",
    "PLUGINS_ENABLED",
    "PLUGIN_CALL_TIMEOUT_SECONDS",
    "PLUGIN_ENTRY_POINT_GROUP",
    "PLUGIN_HANDLER_KINDS",
    "PLUGIN_TOOL_MODES",
    "Path",
    "PluginError",
    "PluginManifest",
    "PluginTool",
    "Session",
    "SessionEventStore",
    "WORKSPACE_PLUGIN_DIRECTORY",
    "WorkspacePathError",
    "_EXACT_TOOL_CATEGORIES",
    "_HANDLER_RUNNER",
    "_NATIVE_TOOL_CATEGORY_RULES",
    "_handler_timeout",
    "_require_mapping",
    "_require_string",
    "_require_string_list",
    "_workspace_module_path",
    "categorize_native_tool",
    "contextlib",
    "dataclass",
    "field",
    "hashlib",
    "importlib",
    "json",
    "os",
    "parse_manifest",
    "read_manifest_file",
    "resolve_within_root",
    "select",
    "shutil",
    "signal",
    "subprocess",
    "sys",
    "uuid",
    "workspace_root_for",
]
