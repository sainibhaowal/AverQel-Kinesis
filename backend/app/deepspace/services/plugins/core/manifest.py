from __future__ import annotations

from typing import Literal

from .shared import (
    PLUGIN_CALL_TIMEOUT_SECONDS,
    Any,
    dataclass,
    field,
)  # noqa: F401


class PluginError(ValueError):
    """A plugin manifest or a plugin call was rejected."""


@dataclass(frozen=True, slots=True)
class PluginTool:
    """One tool a plugin offers the model.

    Attributes:
        name: The tool name the model calls.
        description: What the tool does, in one sentence.
        parameters: The JSON schema of the tool's arguments.
        mode: The execution mode the policy reads: ``read``, ``write`` or
            ``interactive``.
    """

    name: str
    description: str
    parameters: dict[str, Any]
    mode: Literal["read", "write", "interactive"]


@dataclass(frozen=True, slots=True)
class PluginManifest:
    """One plugin's declaration.

    Attributes:
        id: The plugin's unique id.
        name: The plugin's human name.
        version: The plugin's version.
        description: What the plugin does.
        source: Where the plugin came from: ``builtin``, ``deployment``,
            ``package`` or ``workspace``.
        path: The manifest's path, when it has one.
        tools: The tools the plugin offers.
        guidance: The instructions the plugin adds to the system prompt.
        allow_tools: The tool names the plugin permits, empty for no extra
            permission.
        deny_tools: The tool names the plugin refuses, which always win.
        handler: The handler, ``module:function``.  A command handler holds
            the command line instead.
        handler_module: The workspace file that holds the handler's module.
        handler_kind: How the handler runs: ``python``, ``command`` or the
            product-owned ``native`` adapter.
        handler_timeout_seconds: The longest a command handler may take.
        command: The command that answers a tool call over stdio JSON-RPC.
        settings: The plugin's own settings and their defaults.
        enabled_by_default: Whether a conversation runs the plugin when the
            deployment has no opinion.
        native_tool: The native registry tool this manifest represents, when
            this is a generated built-in adapter.
    """

    id: str
    name: str
    version: str
    description: str
    source: Literal["builtin", "deployment", "package", "workspace"]
    path: str | None = None
    tools: tuple[PluginTool, ...] = ()
    guidance: str = ""
    allow_tools: tuple[str, ...] = ()
    deny_tools: tuple[str, ...] = ()
    handler: str | None = None
    handler_module: str | None = None
    handler_kind: Literal["python", "command", "native"] = "python"
    handler_timeout_seconds: float = PLUGIN_CALL_TIMEOUT_SECONDS
    command: tuple[str, ...] = ()
    settings: dict[str, Any] = field(default_factory=dict)
    enabled_by_default: bool = False
    native_tool: str | None = None

    def tool(self, name: str) -> PluginTool | None:
        """Return one of the plugin's tools.

        Args:
            name: The tool name.

        Returns:
            The tool, or None when the plugin does not offer it.
        """
        for tool in self.tools:
            if tool.name == name:
                return tool
        return None
