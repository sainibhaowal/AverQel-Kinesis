from __future__ import annotations

from typing import Any

from .discovery import (
    _manifest_tool_name,
    _native_plugin_manifests,
    builtin_plugin_directory,
    deployment_plugin_directory,
)  # noqa: F401  # noqa: F401
from .manifest import PluginManifest
from .shared import dataclass  # noqa: F401


class PluginRegistry:
    """The plugins the product can offer.

    The registry is process-wide.  It reads the three plugin sources and
    keeps the manifests that were usable.  A plugin whose id appears twice
    is refused, so a deployment plugin cannot silently replace a built-in
    one.

    The deployment's own decisions live here as well: a plugin the
    deployment disabled is no longer offered, and a plugin the deployment
    removed is forgotten.  Both decisions survive a reload, because a
    reload re-reads the sources and must not undo what the deployment
    chose.
    """

    def __init__(self, *, include_native_adapters: bool = False) -> None:
        """Create an empty registry.

        Args:
            include_native_adapters: Whether this process-wide registry also
                publishes the core native tool adapters.  Isolated registries
                used for plugin discovery and management contain only declared
                optional plugins.
        """
        self._manifests: dict[str, PluginManifest] = {}
        self._errors: list[str] = []
        self._disabled: set[str] = set()
        self._removed: set[str] = set()
        self._include_native_adapters = include_native_adapters

    def _ensure_native_plugins(self) -> None:
        """Add adapters for native tools once their registries are ready."""
        if not self._include_native_adapters:
            return
        existing_tool_names = {
            name
            for manifest in self._manifests.values()
            for tool in manifest.tools
            if (name := _manifest_tool_name(tool))
        }
        declared_tool_names = {
            name
            for manifest in self._manifests.values()
            if manifest.native_tool is None
            for tool in manifest.tools
            if (name := _manifest_tool_name(tool))
        }
        for manifest in _native_plugin_manifests(existing_tool_names=existing_tool_names):
            if (
                manifest.native_tool not in declared_tool_names
                and manifest.id not in self._removed
                and manifest.id not in self._manifests
            ):
                self._manifests[manifest.id] = manifest
        # A re-entrant refresh can discover a declared plugin after the
        # native pass began.  Keep the declared plugin as the single owner of
        # a tool even in that startup order.
        declared_tool_names = {
            name
            for manifest in self._manifests.values()
            if manifest.native_tool is None
            for tool in manifest.tools
            if (name := _manifest_tool_name(tool))
        }
        for plugin_id, manifest in tuple(self._manifests.items()):
            if manifest.native_tool in declared_tool_names:
                del self._manifests[plugin_id]

    def refresh(self, *, settings: Any = None) -> list[PluginManifest]:
        """Read every plugin source again.

        The deployment's decisions survive the refresh: a plugin the
        deployment disabled stays disabled, and a plugin the deployment
        removed stays forgotten.

        Args:
            settings: The deployment settings, when the caller has them.

        Returns:
            The manifests the deployment now offers.
        """
        from app.deepspace.services.plugins import core as _pm

        manifests: list[PluginManifest] = []
        errors: list[str] = []
        for found in (
            _pm.discover_directory_plugins(builtin_plugin_directory(), source="builtin"),
            _pm.discover_directory_plugins(
                deployment_plugin_directory(settings), source="deployment"
            ),
            _pm.discover_package_plugins(),
        ):
            for manifest in found:
                if manifest.id in {item.id for item in manifests}:
                    errors.append(
                        f"The plugin {manifest.id!r} is declared more than once; "
                        "the first declaration wins."
                    )
                    continue
                manifests.append(manifest)
        self._manifests = {
            manifest.id: manifest for manifest in manifests if manifest.id not in self._removed
        }
        self._errors = errors
        self._ensure_native_plugins()
        return self.all()

    def all(self) -> list[PluginManifest]:
        """Return every plugin the deployment offers.

        A plugin the deployment disabled is not offered, whatever the
        sources declare.

        Returns:
            The manifests, in a stable order.
        """
        self._ensure_native_plugins()
        return [
            manifest for manifest in self._manifests.values() if manifest.id not in self._disabled
        ]

    def known(self) -> list[PluginManifest]:
        """Return every plugin the registry read, offered or not.

        A plugin the deployment disabled stays in this list, so a caller
        can tell a plugin that is switched off from a plugin that does not
        exist.

        Returns:
            The manifests, in a stable order.
        """
        self._ensure_native_plugins()
        return list(self._manifests.values())

    def get(self, plugin_id: str) -> PluginManifest | None:
        """Return one plugin.

        Args:
            plugin_id: The plugin's id.

        Returns:
            The manifest, or None when the plugin is not known.
        """
        self._ensure_native_plugins()
        return self._manifests.get(plugin_id)

    def enabled(self, plugin_id: str) -> bool:
        """Return whether the deployment offers one plugin.

        Args:
            plugin_id: The plugin's id.

        Returns:
            Whether the plugin is known and the deployment offers it.
        """
        self._ensure_native_plugins()
        if plugin_id not in self._manifests:
            return False
        return plugin_id not in self._disabled

    def set_enabled(self, plugin_id: str, enabled: bool) -> bool:
        """Mark one plugin enabled or disabled for the deployment.

        A disabled plugin is not offered, so a conversation cannot switch
        it on.  The decision is remembered in the registry and survives a
        reload.

        Args:
            plugin_id: The plugin's id.
            enabled: Whether the deployment offers the plugin.

        Returns:
            Whether the plugin is known to the registry.
        """
        if plugin_id not in self._manifests:
            return False
        if enabled:
            self._disabled.discard(plugin_id)
        else:
            self._disabled.add(plugin_id)
        return True

    def remove(self, plugin_id: str) -> bool:
        """Forget one plugin for the whole deployment.

        The plugin stays forgotten across a reload, because the sources
        still declare it and the deployment chose to drop it.

        Args:
            plugin_id: The plugin's id.

        Returns:
            Whether the plugin was there.
        """
        if plugin_id not in self._manifests:
            return False
        del self._manifests[plugin_id]
        self._disabled.discard(plugin_id)
        self._removed.add(plugin_id)
        return True

    def reload(self, settings: Any = None) -> list[PluginManifest]:
        """Re-read every plugin source, keeping the deployment's decisions.

        Args:
            settings: The deployment settings, when the caller has them.

        Returns:
            The manifests the deployment now offers.
        """
        return self.refresh(settings=settings)

    def errors(self) -> list[str]:
        """Return the problems the last refresh found.

        Returns:
            The messages, empty when every source was clean.
        """
        return list(self._errors)

    def enabled_by_default(self) -> tuple[str, ...]:
        """Return the plugins a conversation runs when nothing else says.

        Returns:
            The plugin ids.
        """
        self._ensure_native_plugins()
        return tuple(
            manifest.id
            for manifest in self._manifests.values()
            if manifest.enabled_by_default and manifest.id not in self._disabled
        )


@dataclass(frozen=True, slots=True)
class PluginScope:
    """The plugins one conversation may run.

    The deployment's plugins are process-wide, so they come from the
    registry.  A plugin the conversation's own workspace holds belongs to
    that conversation alone, so the scope holds it itself.

    Attributes:
        registry: The process-wide registry.
        workspace: The plugins the conversation's workspace holds.
    """

    registry: PluginRegistry
    workspace: tuple[PluginManifest, ...] = ()

    def get(self, plugin_id: str) -> PluginManifest | None:
        """Return one plugin.

        Args:
            plugin_id: The plugin's id.

        Returns:
            The manifest, or None when the plugin is not known.
        """
        for manifest in self.workspace:
            if manifest.id == plugin_id:
                return manifest
        return self.registry.get(plugin_id)

    def known(self) -> list[PluginManifest]:
        """Return every plugin the scope holds, offered or not.

        Returns:
            The manifests, in a stable order.
        """
        return [*self.registry.known(), *self.workspace]

    def all(self) -> list[PluginManifest]:
        """Return every plugin the scope offers.

        Returns:
            The manifests, in a stable order.
        """
        return [*self.registry.all(), *self.workspace]

    def enabled_by_default(self) -> tuple[str, ...]:
        """Return the plugins a conversation runs when nothing else says.

        Returns:
            The plugin ids.
        """
        return (
            *self.registry.enabled_by_default(),
            *(manifest.id for manifest in self.workspace if manifest.enabled_by_default),
        )


_PLUGIN_REGISTRY = PluginRegistry(include_native_adapters=True)
