from __future__ import annotations

import json
import shutil
import subprocess
from pathlib import Path
from typing import Any

from .execution import (
    _cage_argv,
    plugin_environment,
)  # noqa: F401
from .manifest import PluginError, PluginManifest
from .registry_and_scope import PluginScope
from .shared import (
    PLUGINS_ENABLED,
    DeepSpaceSessionEvent,
    Session,
    SessionEventStore,
    select,
    uuid,
)  # noqa: F401


class PluginStateService:
    """Which plugins one conversation runs.

    The state is recorded in the typed session log as a
    ``plugins/enabled`` event, so it survives a restart by replay and
    cannot be changed out of band.  The deployment's own policy always
    wins: a plugin the deployment disabled cannot be switched on here.
    """

    def __init__(self, db: Session) -> None:
        """Create the service.

        Args:
            db: The database session.
        """
        self.db = db
        self.events = SessionEventStore(db)

    def recorded_plugins(
        self, *, tenant_id: uuid.UUID, user_id: uuid.UUID, conversation_id: uuid.UUID
    ) -> tuple[str, ...] | None:
        """Read the conversation's last recorded plugin set.

        Args:
            tenant_id: The owning tenant.
            user_id: The owning user.
            conversation_id: The conversation to read.

        Returns:
            The recorded plugin ids, or None when the conversation never
            recorded a set.
        """
        events = (
            self.db.execute(
                select(DeepSpaceSessionEvent)
                .where(
                    DeepSpaceSessionEvent.tenant_id == tenant_id,
                    DeepSpaceSessionEvent.user_id == user_id,
                    DeepSpaceSessionEvent.conversation_id == conversation_id,
                    DeepSpaceSessionEvent.event_type == PLUGINS_ENABLED,
                )
                .order_by(DeepSpaceSessionEvent.seq.desc())
                .limit(1)
            )
            .scalars()
            .all()
        )
        if not events:
            return None
        payload: object = events[0].payload
        if not isinstance(payload, dict):
            return None
        enabled = payload.get("enabled")
        if not isinstance(enabled, list):
            return None
        return tuple(str(item) for item in enabled if isinstance(item, str))

    def effective_plugins(
        self,
        *,
        tenant_id: uuid.UUID,
        user_id: uuid.UUID,
        conversation_id: uuid.UUID,
        deployment_enabled: tuple[str, ...] | None = None,
        scope: PluginScope | None = None,
    ) -> tuple[str, ...]:
        """Resolve the plugins one call runs with.

        The deployment's policy wins.  A plugin the deployment did not
        enable is never offered, whatever the conversation recorded.  A
        plugin the conversation's own workspace holds is offered to that
        conversation, so the scope carries it.

        Args:
            tenant_id: The owning tenant.
            user_id: The owning user.
            conversation_id: The conversation the call belongs to.
            deployment_enabled: The plugins the deployment permits, when the
                deployment has an opinion.
            scope: The conversation's plugin scope, when the caller has one.

        Returns:
            The plugin ids.
        """
        offered = scope.all() if scope is not None else _plugins_facade().plugin_registry().all()
        permitted = (
            set(deployment_enabled)
            if deployment_enabled is not None
            else {manifest.id for manifest in offered}
        )
        recorded = self.recorded_plugins(
            tenant_id=tenant_id, user_id=user_id, conversation_id=conversation_id
        )
        defaults = (
            scope.enabled_by_default()
            if scope is not None
            else _plugins_facade().plugin_registry().enabled_by_default()
        )
        if recorded is None:
            return tuple(plugin_id for plugin_id in defaults if plugin_id in permitted)
        return tuple(plugin_id for plugin_id in recorded if plugin_id in permitted)

    def set_plugins(
        self,
        *,
        tenant_id: uuid.UUID,
        user_id: uuid.UUID,
        conversation_id: uuid.UUID,
        enabled: tuple[str, ...],
        scope: PluginScope | None = None,
    ) -> dict[str, Any]:
        """Record the conversation's plugin set.

        Args:
            tenant_id: The owning tenant.
            user_id: The owning user.
            conversation_id: The conversation to change.
            enabled: The plugin ids the conversation runs.
            scope: The conversation's plugin scope, when the caller has one.

        Returns:
            The recorded state.
        """
        offered = scope.all() if scope is not None else _plugins_facade().plugin_registry().all()
        known = {manifest.id for manifest in offered}
        accepted = tuple(plugin_id for plugin_id in enabled if plugin_id in known)
        self.events.append(
            tenant_id=tenant_id,
            user_id=user_id,
            conversation_id=conversation_id,
            event_type=PLUGINS_ENABLED,
            payload={"enabled": list(accepted)},
        )
        self.db.commit()
        return {"enabled": list(accepted)}

    def set_plugin_enabled(
        self,
        *,
        tenant_id: uuid.UUID,
        user_id: uuid.UUID,
        conversation_id: uuid.UUID,
        plugin_id: str,
        enabled: bool,
        scope: PluginScope | None = None,
    ) -> dict[str, Any]:
        """Switch one plugin on or off for the conversation.

        The conversation's set is recorded in the typed session log as a
        ``plugins/enabled`` event, so the change survives a restart by
        replay.  The deployment's policy still wins: a plugin the
        deployment does not offer cannot be switched on here.

        Args:
            tenant_id: The owning tenant.
            user_id: The owning user.
            conversation_id: The conversation to change.
            plugin_id: The plugin to switch on or off.
            enabled: Whether the conversation runs the plugin.
            scope: The conversation's plugin scope, when the caller has one.

        Returns:
            The recorded state: the plugin, whether it is on, and the
            conversation's plugin set.

        Raises:
            PluginError: When the plugin is not known, or the deployment
                does not offer it and the caller wants it switched on.
        """
        registry = _plugins_facade().plugin_registry()
        manifest = scope.get(plugin_id) if scope is not None else registry.get(plugin_id)
        if manifest is None:
            raise PluginError(f"No plugin with the id {plugin_id!r} is installed.")
        if enabled and not self._deployment_offers(manifest, scope=scope):
            raise PluginError(f"The deployment does not offer the plugin {plugin_id!r}.")
        recorded = self.recorded_plugins(
            tenant_id=tenant_id, user_id=user_id, conversation_id=conversation_id
        )
        current = (
            recorded
            if recorded is not None
            else self.effective_plugins(
                tenant_id=tenant_id,
                user_id=user_id,
                conversation_id=conversation_id,
                scope=scope,
            )
        )
        updated = tuple(item for item in current if item != plugin_id)
        if enabled:
            updated = (*updated, plugin_id)
        state = self.set_plugins(
            tenant_id=tenant_id,
            user_id=user_id,
            conversation_id=conversation_id,
            enabled=updated,
            scope=scope,
        )
        return {
            "plugin_id": plugin_id,
            "enabled": enabled,
            "plugins": list(state["enabled"]),
        }

    @staticmethod
    def _deployment_offers(manifest: PluginManifest, *, scope: PluginScope | None) -> bool:
        """Report whether the deployment offers one plugin.

        A plugin the conversation's workspace holds belongs to that
        conversation, so the deployment's own on/off state does not apply
        to it.

        Args:
            manifest: The plugin's manifest.
            scope: The conversation's plugin scope, when the caller has one.

        Returns:
            Whether the deployment offers the plugin.
        """
        if scope is not None and manifest.source == "workspace":
            return True
        return bool(_plugins_facade().plugin_registry().enabled(manifest.id))


class PluginCommandBridge:
    """A plugin that answers tool calls from another language.

    The plugin ships a command that speaks JSON-RPC over stdio.  The
    product sends one request per call and reads one response.  An AverQel
    plugin uses this shape, so a vendor plugin joins the product without
    the product learning its language.

    The command is started on first use and kept for the process's life.
    It runs in the deployment's cage, in the conversation's workspace, so a
    plugin that speaks another language is confined like every other
    extension.  A command that cannot be started, or that answers with a
    malformed response, fails the call with a typed error rather than
    hanging.
    """

    def __init__(
        self,
        manifest: PluginManifest,
        *,
        root: Path | None = None,
        settings: Any = None,
        context: Any = None,
    ) -> None:
        """Create the bridge.

        Args:
            manifest: The plugin's manifest.
            root: The workspace the plugin's command runs in, when the
                caller knows it.
            settings: The deployment settings, which choose the cage.
            context: The calling request's tool context, when there is one.
        """
        self.manifest = manifest
        self._root = root
        self._settings = settings
        self._context = context
        self._process: subprocess.Popen[str] | None = None

    def _start(self) -> subprocess.Popen[str]:
        """Start the plugin's command.

        Returns:
            The running process.

        Raises:
            PluginError: When the command cannot be started.
        """
        if self._process is not None and self._process.poll() is None:
            return self._process
        if not self.manifest.command:
            raise PluginError(f"The plugin {self.manifest.id!r} declares no command.")
        executable = shutil.which(self.manifest.command[0]) or self.manifest.command[0]
        argv = [executable, *self.manifest.command[1:]]
        if self._root is not None:
            caged = _cage_argv(
                argv, root=self._root, settings=self._settings, context=self._context
            )
            if not caged:
                raise PluginError(
                    "This host offers no sandbox, so extension code is not run. Install "
                    "bubblewrap, or turn extension code off with deepspace_plugin_code_enabled."
                )
            argv = caged
        try:
            self._process = subprocess.Popen(  # noqa: S603 - the command is the plugin's own
                argv,
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
                stderr=subprocess.DEVNULL,
                env=plugin_environment(self._root),
                text=True,
                bufsize=1,
            )
        except OSError as exc:
            raise PluginError(
                f"The plugin {self.manifest.id!r} could not be started: {exc}"
            ) from exc
        return self._process

    def call(self, tool_name: str, arguments: dict[str, Any]) -> dict[str, Any]:
        """Run one tool call in the plugin.

        Args:
            tool_name: The tool the model called.
            arguments: The tool's arguments.

        Returns:
            The plugin's result.

        Raises:
            PluginError: When the plugin cannot answer.
        """
        process = self._start()
        request = {
            "jsonrpc": "2.0",
            "id": str(uuid.uuid4()),
            "method": "tools/call",
            "params": {"name": tool_name, "arguments": arguments},
        }
        try:
            assert process.stdin is not None
            assert process.stdout is not None
            process.stdin.write(json.dumps(request) + "\n")
            process.stdin.flush()
            line = process.stdout.readline()
        except (OSError, AssertionError) as exc:
            raise PluginError(
                f"The plugin {self.manifest.id!r} did not answer the call: {exc}"
            ) from exc
        if not line:
            raise PluginError(f"The plugin {self.manifest.id!r} closed before answering.")
        try:
            response = json.loads(line)
        except ValueError as exc:
            raise PluginError(
                f"The plugin {self.manifest.id!r} answered with something that is not JSON."
            ) from exc
        if not isinstance(response, dict):
            raise PluginError(f"The plugin {self.manifest.id!r} answered with an invalid response.")
        if "error" in response:
            error = response.get("error")
            message = ""
            if isinstance(error, dict):
                message = str(error.get("message") or "The plugin reported an error.")
            raise PluginError(message or f"The plugin {self.manifest.id!r} reported an error.")
        result = response.get("result")
        if not isinstance(result, dict):
            raise PluginError(f"The plugin {self.manifest.id!r} answered with an invalid result.")
        return result

    def close(self) -> None:
        """Stop the plugin's command."""
        process = self._process
        self._process = None
        if process is None:
            return
        try:
            if process.stdin is not None:
                process.stdin.close()
            process.terminate()
            process.wait(timeout=5)
        except (OSError, subprocess.TimeoutExpired):
            try:
                process.kill()
            except OSError:
                pass

    def __enter__(self) -> PluginCommandBridge:
        return self

    def __exit__(self, *_exc_info: object) -> None:
        self.close()


def _plugins_facade() -> Any:
    from app.deepspace.services.plugins import core as _m

    return _m
