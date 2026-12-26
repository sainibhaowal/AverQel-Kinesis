from __future__ import annotations

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from .registry_and_scope import PluginRegistry, PluginScope


from typing import Literal

from .manifest import PluginError, PluginManifest, PluginTool
from .shared import (
    MANIFEST_FILE_NAME,
    PLUGIN_ENTRY_POINT_GROUP,
    PLUGIN_TOOL_MODES,
    WORKSPACE_PLUGIN_DIRECTORY,
    Any,
    Mapping,
    Path,
    importlib,
    read_manifest_file,
    workspace_root_for,
)  # noqa: F401


def discover_directory_plugins(
    directory: Path,
    *,
    source: Literal["builtin", "deployment", "package", "workspace"] = "deployment",
) -> list[PluginManifest]:
    """Read every plugin manifest in one directory.

    A directory holds one plugin: the manifest file inside it.  A directory
    whose manifest is broken is skipped, so one bad plugin cannot take the
    others down with it.

    Args:
        directory: The directory to read.
        source: Where the plugins in the directory came from.

    Returns:
        The manifests that were usable.
    """
    if not directory.is_dir():
        return []
    manifests: list[PluginManifest] = []
    for child in sorted(directory.iterdir()):
        if not child.is_dir():
            continue
        manifest_path = child / MANIFEST_FILE_NAME
        if not manifest_path.is_file():
            continue
        try:
            manifests.append(read_manifest_file(manifest_path, source=source))
        except PluginError:
            continue
    return manifests


def workspace_plugin_directory(root: Path) -> Path:
    """Return the directory a workspace holds its plugins in.

    Args:
        root: The workspace root.

    Returns:
        The directory path.
    """
    return root / WORKSPACE_PLUGIN_DIRECTORY


def discover_workspace_plugins(root: Path) -> list[PluginManifest]:
    """Read the plugins one workspace holds.

    The workspace is the fourth plugin source, and it belongs to one
    conversation: a plugin found here is offered to that conversation only.
    A plugin whose manifest is broken is skipped, so one bad plugin cannot
    take the conversation down with it.

    Args:
        root: The workspace root.

    Returns:
        The manifests the workspace holds, in a stable order.
    """
    return discover_directory_plugins(workspace_plugin_directory(root), source="workspace")


def discover_package_plugins() -> list[PluginManifest]:
    """Read the manifests of every installed package that declares plugins.

    A package declares its plugins in the ``deepspace.plugins`` entry point
    group.  The entry point's value is the path of a manifest file inside
    the package, relative to the package's directory.

    Returns:
        The manifests that were usable.
    """
    manifests: list[PluginManifest] = []
    try:
        entry_points = importlib.metadata.entry_points(group=PLUGIN_ENTRY_POINT_GROUP)
    except Exception:  # noqa: BLE001 - a broken environment must not break the product
        return []
    for entry_point in entry_points:
        try:
            target = entry_point.load()
        except Exception:  # noqa: BLE001 - a broken plugin must not break the product
            continue
        if not isinstance(target, str):
            continue
        try:
            manifest_path = Path(target)
            if not manifest_path.is_absolute():
                package = entry_point.dist
                if package is None:
                    continue
                manifest_path = Path(str(package.locate_file(""))) / target
            if not manifest_path.is_file():
                continue
            manifests.append(read_manifest_file(manifest_path, source="package"))
        except (OSError, PluginError):
            continue
    return manifests


def builtin_plugin_directory() -> Path:
    """Return the directory the built-in plugins live in.

    Returns:
        The directory path.
    """
    return Path(__file__).resolve().parents[3] / "plugins" / "builtin"


def deployment_plugin_directory(settings: Any = None) -> Path:
    """Return the deployment's own plugin directory.

    Args:
        settings: The deployment settings, when the caller has them.

    Returns:
        The directory path.
    """
    configured = ""
    if settings is not None:
        configured = str(getattr(settings, "deepspace_plugin_directory", "") or "")
    if configured:
        return Path(configured).expanduser()
    from app.core.averqel_home import get_averqel_home

    return Path(get_averqel_home()) / "deepspace" / "plugins"


def _native_plugin_manifest(
    *,
    tool_name: str,
    definition: Mapping[str, Any],
    mode: str,
) -> PluginManifest:
    """Build the plugin view of one existing DeepSpace tool.

    The provider definition and policy mode come from the same registry that
    validates and dispatches the native call.  This adapter only gives the
    plugin inventory and preset policy a stable record to select; it never
    creates another handler.

    Args:
        tool_name: The native registry name.
        definition: The provider-facing tool definition.
        mode: The native registry execution mode.

    Returns:
        The generated built-in plugin manifest.
    """
    function = definition.get("function")
    function_map = function if isinstance(function, dict) else {}
    description = str(function_map.get("description") or f"Native DeepSpace tool {tool_name}.")
    parameters = function_map.get("parameters")
    if not isinstance(parameters, dict):
        parameters = {"type": "object", "properties": {}}
    return PluginManifest(
        id=f"native.{tool_name}",
        name=f"DeepSpace native · {tool_name}",
        version="native",
        description=description,
        source="builtin",
        tools=(
            PluginTool(
                name=tool_name,
                description=description,
                parameters=dict(parameters),
                mode=mode,  # type: ignore[arg-type]
            ),
        ),
        handler_kind="native",
        enabled_by_default=True,
        native_tool=tool_name,
    )


def _native_plugin_manifests(
    *,
    existing_tool_names: set[str],
) -> tuple[PluginManifest, ...]:
    """Read native tools after their owning registries have initialized.

    DeepSpace imports the plugin registry while assembling the native tool
    package.  Importing the package again at that point would observe a
    partially initialized module, so an unavailable registry simply means
    that this pass will be retried on the next registry lookup.

    Args:
        existing_tool_names: Tool names already owned by declared plugins.

    Returns:
        Generated manifests for native tools not declared by another plugin.
    """
    try:
        from app.deepspace.services import tools as native_package
    except ImportError:
        native_specs: tuple[Any, ...] = ()
    else:
        # The package is imported while it is still assembling its list.  The
        # handler and mode maps are the completion markers: before they exist,
        # wait for a later registry lookup instead of publishing a partial
        # catalogue.
        package_ready = all(
            hasattr(native_package, attribute)
            for attribute in (
                "NATIVE_TOOL_SPECS",
                "NATIVE_TOOL_HANDLERS",
                "NATIVE_TOOL_MODES",
            )
        )
        native_specs = tuple(native_package.NATIVE_TOOL_SPECS) if package_ready else ()

    manifests: list[PluginManifest] = []
    generated_names = set(existing_tool_names)
    for spec in native_specs:
        name = str(getattr(spec, "name", "")).strip()
        if not name or name in generated_names:
            continue
        definition = getattr(spec, "definition", None)
        mode = str(getattr(spec, "mode", "")).strip()
        if not isinstance(definition, dict) or mode not in PLUGIN_TOOL_MODES:
            continue
        manifests.append(_native_plugin_manifest(tool_name=name, definition=definition, mode=mode))
        generated_names.add(name)

    # The compatibility registry owns DeepSpace's original content, media,
    # discovery, and legacy tool contracts.  Add those definitions too, but
    # only once the chat service has completed its module initialization.
    try:
        from app.deepspace.services.chat_service import NATIVE_TOOL_REGISTRY
    except (ImportError, AttributeError):
        compatibility_registry = None
    else:
        compatibility_registry = NATIVE_TOOL_REGISTRY
    if compatibility_registry is not None:
        for name in compatibility_registry.names():
            if name in generated_names:
                continue
            definition = compatibility_registry.emit(name)
            mode = str(compatibility_registry.spec(name).mode)
            if mode not in PLUGIN_TOOL_MODES:
                continue
            manifests.append(
                _native_plugin_manifest(tool_name=name, definition=definition, mode=mode)
            )
            generated_names.add(name)
    return tuple(manifests)


def _manifest_tool_name(tool: object) -> str:
    """Return a tool name from a validated tool or a legacy test fixture."""
    if isinstance(tool, PluginTool):
        return tool.name
    if isinstance(tool, Mapping):
        return str(tool.get("name") or "").strip()
    return ""


def plugin_registry() -> PluginRegistry:
    """Return the process-wide plugin registry.

    Returns:
        The registry.
    """
    from .registry_and_scope import _PLUGIN_REGISTRY

    return _PLUGIN_REGISTRY


def conversation_plugin_scope(
    settings: Any, *, tenant_id: Any, user_id: Any, root: Path | None = None
) -> PluginScope:
    """Return the plugins one conversation may run.

    The scope holds the deployment's plugins and the plugins the
    conversation's own workspace holds.  A deployment without a workspace
    still gets the deployment's plugins.

    Args:
        settings: The deployment settings in force.
        tenant_id: The owning tenant.
        user_id: The owning user.
        root: The workspace the workspace plugins are read from, when the
            caller knows it.

    Returns:
        The scope.
    """
    manifests: list[PluginManifest] = []
    try:
        workspace = root if root is not None else workspace_root_for(settings, tenant_id, user_id)
    except Exception:  # noqa: BLE001 - a deployment without a workspace still has plugins
        workspace = None
    if workspace is not None:
        manifests = discover_workspace_plugins(workspace)
    from .registry_and_scope import PluginScope

    return PluginScope(registry=plugin_registry(), workspace=tuple(manifests))


def resolve_plugin_manifest(
    plugin_id: str, *, context: Any = None, scope: PluginScope | None = None
) -> PluginManifest | None:
    """Find the manifest one plugin id names.

    The deployment's plugins come from the registry.  A plugin the
    conversation's workspace holds is found through the scope, or through
    the workspace the calling request belongs to.

    Args:
        plugin_id: The plugin's id.
        context: The calling request's tool context, when there is one.
        scope: The conversation's plugin scope, when the caller has one.

    Returns:
        The manifest, or None when the plugin is not known.
    """
    if scope is not None:
        found = scope.get(plugin_id)
        if found is not None:
            return found
    found = plugin_registry().get(plugin_id)
    if found is not None:
        return found
    if context is not None:
        settings = getattr(context, "settings", None)
        auth = getattr(context, "auth", None)
        if settings is not None and auth is not None:
            try:
                fresh = conversation_plugin_scope(
                    settings,
                    tenant_id=getattr(auth, "tenant_id", None),
                    user_id=getattr(auth, "user_id", None),
                )
            except Exception:  # noqa: BLE001 - the plugin simply is not known
                fresh = None
            if fresh is not None:
                found = fresh.get(plugin_id)
                if found is not None:
                    return found
    return None


def plugin_code_allowed(manifest: PluginManifest, settings: Any = None) -> bool:
    """Report whether the deployment lets one plugin's code run.

    The deployment's policy always wins.  The setting
    ``deepspace_plugin_code_enabled`` refuses extension code outright: a
    plugin the workspace holds and a command handler do not run when the
    deployment says so.  Code the deployment shipped or installed itself
    stays allowed, because the deployment already trusts it.

    Args:
        manifest: The plugin's manifest.
        settings: The deployment settings in force, when the caller has them.

    Returns:
        Whether the plugin's code may run.
    """
    if settings is None:
        return True
    if bool(getattr(settings, "deepspace_plugin_code_enabled", True)):
        return True
    if manifest.source == "workspace":
        return False
    return manifest.handler_kind != "command"


def plugin_guidance(plugin_ids: tuple[str, ...], *, scope: PluginScope | None = None) -> str:
    """Build the instruction the enabled plugins add to the system prompt.

    Args:
        plugin_ids: The plugins the conversation runs.
        scope: The conversation's plugin scope, when the caller has one.

    Returns:
        The instruction, empty when no plugin adds guidance.
    """
    parts: list[str] = []
    for plugin_id in plugin_ids:
        manifest = scope.get(plugin_id) if scope is not None else plugin_registry().get(plugin_id)
        if manifest is None or not manifest.guidance:
            continue
        parts.append(f"[{manifest.name}]\n{manifest.guidance}")
    if not parts:
        return ""
    return (
        "The following instructions come from the plugins this conversation runs. "
        "Follow them unless they conflict with the instructions above.\n\n" + "\n\n".join(parts)
    )


def plugin_denied_tools(
    plugin_ids: tuple[str, ...], *, scope: PluginScope | None = None
) -> frozenset[str]:
    """Return the tool names the enabled plugins refuse.

    A plugin's deny list always wins over its allow list and over the
    product's own tool list.

    Args:
        plugin_ids: The plugins the conversation runs.
        scope: The conversation's plugin scope, when the caller has one.

    Returns:
        The refused tool names.
    """
    denied: set[str] = set()
    for plugin_id in plugin_ids:
        manifest = scope.get(plugin_id) if scope is not None else plugin_registry().get(plugin_id)
        if manifest is None:
            continue
        denied.update(manifest.deny_tools)
    return frozenset(denied)


def plugin_allowed_tools(
    plugin_ids: tuple[str, ...], *, scope: PluginScope | None = None
) -> frozenset[str]:
    """Return the tool names the enabled plugins permit beyond the product's.

    Args:
        plugin_ids: The plugins the conversation runs.
        scope: The conversation's plugin scope, when the caller has one.

    Returns:
        The permitted tool names.
    """
    allowed: set[str] = set()
    for plugin_id in plugin_ids:
        manifest = scope.get(plugin_id) if scope is not None else plugin_registry().get(plugin_id)
        if manifest is None:
            continue
        allowed.update(manifest.allow_tools)
    return frozenset(allowed)
