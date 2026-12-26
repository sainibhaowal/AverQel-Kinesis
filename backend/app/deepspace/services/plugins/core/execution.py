from __future__ import annotations

from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from .registry_and_scope import PluginScope
    from .state_and_bridge import PluginCommandBridge


from .discovery import (
    conversation_plugin_scope,
    plugin_code_allowed,
    plugin_registry,
    resolve_plugin_manifest,
)
from .manifest import PluginError, PluginManifest, PluginTool
from .shared import (
    _HANDLER_RUNNER,
    CORE_RUNTIME_COMPONENTS,
    Any,
    Mapping,
    ModuleType,
    Path,
    WorkspacePathError,
    categorize_native_tool,
    contextlib,
    hashlib,
    importlib,
    json,
    os,
    resolve_within_root,
    shutil,
    signal,
    subprocess,
    sys,
    workspace_root_for,
)  # noqa: F401  # noqa: F401


def load_python_handler(handler: str) -> Any:
    """Import the Python handler a plugin declares.

    Args:
        handler: The handler, ``module:function``.

    Returns:
        The callable.

    Raises:
        PluginError: When the handler cannot be imported.
    """
    module_name, _, attribute = handler.partition(":")
    if not module_name or not attribute:
        raise PluginError("A plugin handler must be written as 'module:function'.")
    try:
        module = importlib.import_module(module_name)
    except ImportError as exc:
        raise PluginError(f"The plugin handler {handler!r} could not be imported.") from exc
    target = getattr(module, attribute, None)
    if target is None or not callable(target):
        raise PluginError(f"The plugin handler {handler!r} is not callable.")
    return target


def plugin_environment(root: Path | None = None) -> dict[str, str]:
    """Build the environment a plugin command receives.

    The environment carries the paths a command needs and none of the
    deployment's secrets.  The home directory is the workspace when the
    caller names one, so the extension never inherits the server user's
    home.

    Args:
        root: The workspace the extension runs in, when the caller knows
            it.

    Returns:
        The environment.
    """
    values: dict[str, str] = {}
    for name in ("PATH", "HOME", "LANG", "LC_ALL", "TMPDIR", "SYSTEMROOT", "TEMP", "TMP"):
        value = os.environ.get(name)
        if value:
            values[name] = value
    if root is not None:
        values["HOME"] = str(root)
    values["DEEPSPACE_PLUGIN"] = "1"
    return values


def _workspace_handler_attribute(manifest: PluginManifest) -> str:
    """Return the name of the function one manifest's handler calls.

    A handler that names its module, ``module:function``, names the
    function after the colon.  A handler that names only the function is
    accepted for a workspace module, because the module the file provides
    is already known.

    Args:
        manifest: The plugin's manifest.

    Returns:
        The function's name.

    Raises:
        PluginError: When the handler names no function.
    """
    _, separator, attribute = str(manifest.handler or "").partition(":")
    name = attribute if separator else str(manifest.handler or "")
    name = name.strip()
    if not name:
        raise PluginError(f"The plugin {manifest.id!r} names no function to call.")
    return name


def _import_workspace_module(manifest: PluginManifest, *, path: Path, root: Path) -> ModuleType:
    """Import the module a workspace plugin's handler lives in.

    The module is loaded from the workspace file itself, so an installed
    package with the same name never answers for it.  The workspace root
    is on the import path while the module loads, so the module's own
    imports resolve inside the workspace first.

    Args:
        manifest: The plugin's manifest.
        path: The module's absolute path inside the workspace.
        root: The workspace root.

    Returns:
        The imported module.

    Raises:
        PluginError: When the module cannot be loaded.
    """
    digest = hashlib.sha256(str(path).encode("utf-8")).hexdigest()[:12]
    module_name = f"deepspace_workspace_plugin_{digest}"
    spec = importlib.util.spec_from_file_location(module_name, path)
    if spec is None or spec.loader is None:
        raise PluginError(
            f"The plugin handler file {manifest.handler_module!r} could not be loaded."
        )
    module = importlib.util.module_from_spec(spec)
    sys.modules[module_name] = module
    sys.path.insert(0, str(root))
    try:
        spec.loader.exec_module(module)
    except (Exception, SystemExit) as exc:
        sys.modules.pop(module_name, None)
        raise PluginError(
            f"The plugin handler file {manifest.handler_module!r} failed to load: {exc}"
        ) from exc
    finally:
        with contextlib.suppress(ValueError):
            sys.path.remove(str(root))
    return module


def load_workspace_handler(manifest: PluginManifest, *, root: Path) -> Any:
    """Import the handler a workspace plugin declares.

    The module is resolved inside the workspace, and a path that leaves the
    workspace is refused.

    Args:
        manifest: The plugin's manifest.
        root: The workspace root that bounds the module.

    Returns:
        The callable.

    Raises:
        PluginError: When the handler cannot be imported.
    """
    if not manifest.handler_module:
        raise PluginError(f"The plugin {manifest.id!r} declares no workspace module.")
    try:
        resolved = resolve_within_root(root, manifest.handler_module)
    except WorkspacePathError as exc:
        raise PluginError(
            f"The plugin handler file {manifest.handler_module!r} leaves the workspace."
        ) from exc
    if not resolved.absolute.is_file():
        raise PluginError(
            f"The plugin handler file {manifest.handler_module!r} is not in the workspace."
        )
    module = _import_workspace_module(manifest, path=resolved.absolute, root=root)
    attribute = _workspace_handler_attribute(manifest)
    target = getattr(module, attribute, None)
    if target is None or not callable(target):
        raise PluginError(f"The plugin handler {manifest.handler!r} is not callable.")
    return target


def _command_program() -> tuple[str, str]:
    """Return the program that runs one command line.

    Returns:
        The program and the flag that takes a command line.
    """
    if os.name == "nt":
        return (os.environ.get("COMSPEC") or "cmd.exe", "/c")
    shell = shutil.which("bash") or shutil.which("sh") or "/bin/sh"
    return (shell, "-c")


def _command_result(stdout: str, stderr: str, exit_code: int) -> dict[str, Any]:
    """Build the result one command handler answers with.

    A command that prints a JSON object answers with that object, so a
    handler can return a structured result.  Any other output is returned
    as text.

    Args:
        stdout: The command's standard output.
        stderr: The command's standard error.
        exit_code: The command's exit code.

    Returns:
        The result.
    """
    text = (stdout or "").strip()
    payload: dict[str, Any] | None = None
    if text:
        try:
            candidate = json.loads(text)
        except ValueError:
            candidate = None
        if isinstance(candidate, dict):
            payload = candidate
    if payload is not None:
        result = dict(payload)
        result.setdefault("status", "ok" if exit_code == 0 else "failed")
        result["exit_code"] = exit_code
        if stderr:
            result["stderr"] = stderr
        return result
    return {
        "status": "ok" if exit_code == 0 else "failed",
        "exit_code": exit_code,
        "output": stdout,
        **({"stderr": stderr} if stderr else {}),
    }


def _stop_process_group(process: subprocess.Popen[str]) -> None:
    """Stop a command that ran past its timeout.

    Args:
        process: The running command.
    """
    try:
        os.killpg(os.getpgid(process.pid), signal.SIGKILL)
    except (ProcessLookupError, PermissionError, OSError):
        with contextlib.suppress(ProcessLookupError, OSError):
            process.kill()


def _effective_mode(context: Any, settings: Any) -> str:
    """Return the containment mode one extension's code runs under.

    The conversation's own mode wins when it has one, so a user can tighten
    one conversation without changing the deployment.  Otherwise the
    deployment's sandbox policy owns it.

    Args:
        context: The calling request's tool context.
        settings: The deployment settings.

    Returns:
        ``read-only``, ``workspace-write``, or ``danger-full-access``.
    """
    conversation_mode = str(getattr(context, "sandbox_mode", "") or "").strip().lower()
    if conversation_mode:
        return conversation_mode
    return str(
        getattr(settings, "deepspace_sandbox_policy", None)
        or getattr(settings, "deepspace_permission_mode", "workspace-write")
    )


def _cage_argv(
    argv: list[str],
    *,
    root: Path,
    settings: Any,
    context: Any = None,
) -> list[str]:
    """Return the argument vector that runs one command inside the cage.

    The cage is the deployment's own: bubblewrap, Landlock, the macOS
    seatbelt profile, or a container.  The conversation's containment mode
    decides how much the cage gives: a read-only conversation gets a
    read-only workspace, and a conversation that asked for full access runs
    without a cage, exactly as its shell commands do.

    A host that offers no cage has no cage, and the caller refuses the call
    rather than running the code unguarded.

    Args:
        argv: The command to run.
        root: The workspace the command runs in.
        settings: The deployment settings.
        context: The calling request's tool context, when there is one.

    Returns:
        The argument vector, or an empty list when the host offers no cage.
    """
    from app.deepspace.services.sandbox.sandbox_backend import build_sandbox_command

    mode = _effective_mode(context, settings)
    if mode == "danger-full-access":
        return list(argv)
    try:
        command = build_sandbox_command(
            settings,
            argv,
            workspace=root,
            cwd=root,
            read_only=mode == "read-only",
            network=False if mode != "danger-full-access" else None,
        )
    except Exception:  # noqa: BLE001 - a cage that cannot be built refuses the call
        return []
    if not command.sandboxed:
        return []
    if mode == "workspace-write" and command.backend not in {"bwrap", "sandbox-exec"}:
        return []
    if mode == "read-only" and command.backend in {"landlock", "windows-acl"}:
        return []
    return list(command.argv)


def run_python_handler(
    manifest: PluginManifest,
    *,
    root: Path,
    arguments: dict[str, Any],
    settings: Any = None,
    context: Any = None,
) -> dict[str, Any]:
    """Run a plugin's Python handler in its own process, inside the cage.

    The handler is imported from the workspace by a small runner program
    that lives in the cage, so the handler cannot read the server's
    memory, and the deployment's cage keeps it inside the workspace.  The
    handler's arguments arrive as JSON and its result leaves as JSON, so a
    handler that hangs, crashes or answers with something unreadable fails
    its call instead of the server.

    Args:
        manifest: The plugin's manifest.
        root: The workspace the handler runs in.
        arguments: The tool's arguments.
        settings: The deployment settings, which choose the cage.
        context: The calling request's tool context, when there is one.  The
            handler receives the workspace, the conversation and the tenant
            as plain data, because it no longer shares a process with the
            server.

    Returns:
        The handler's result.

    Raises:
        PluginError: When the handler cannot run, times out, or answers with
            something unreadable.
    """
    if not manifest.handler_module:
        raise PluginError(f"The plugin {manifest.id!r} declares no workspace module.")
    try:
        resolved = resolve_within_root(root, manifest.handler_module)
    except WorkspacePathError as exc:
        raise PluginError(
            f"The plugin handler file {manifest.handler_module!r} leaves the workspace."
        ) from exc
    if not resolved.absolute.is_file():
        raise PluginError(
            f"The plugin handler file {manifest.handler_module!r} is not in the workspace."
        )
    attribute = _workspace_handler_attribute(manifest)
    # The system interpreter runs the handler, not the deployment's own: the
    # cage does not mount the deployment's directories, and the handler must
    # not be able to import the application's code.  Windows has no such
    # mount, so the deployment's own interpreter runs the handler there.
    interpreter = sys.executable if os.name == "nt" else (shutil.which("python3") or "python3")
    argv = _cage_argv(
        [interpreter, "-c", _HANDLER_RUNNER, str(resolved.absolute), attribute],
        root=root,
        settings=settings,
        context=context,
    )
    if not argv:
        raise PluginError(
            "This host offers no sandbox, so extension code is not run. Install "
            "bubblewrap, or turn extension code off with deepspace_plugin_code_enabled."
        )
    payload = {
        "arguments": arguments,
        "context": {
            "workspace": str(root),
            "conversation_id": str(getattr(context, "conversation_id", "") or ""),
            "tenant_id": str(getattr(getattr(context, "auth", None), "tenant_id", "") or ""),
        },
    }
    try:
        process = subprocess.Popen(  # noqa: S603 - the program is the product's own
            argv,
            cwd=str(root),
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            env=plugin_environment(root),
            text=True,
            start_new_session=True,
        )
    except OSError as exc:
        raise PluginError(f"The plugin {manifest.id!r} could not start: {exc}") from exc
    try:
        stdout, stderr = process.communicate(
            input=json.dumps(payload, default=str),
            timeout=manifest.handler_timeout_seconds,
        )
    except subprocess.TimeoutExpired as exc:
        _stop_process_group(process)
        with contextlib.suppress(subprocess.TimeoutExpired, ValueError):
            process.communicate(timeout=5)
        raise PluginError(
            f"The plugin {manifest.id!r} did not finish within "
            f"{manifest.handler_timeout_seconds:g} seconds."
        ) from exc
    if process.returncode != 0:
        raise PluginError(
            f"The plugin {manifest.id!r} failed: {(stderr or '').strip()[:500] or 'no output'}"
        )
    try:
        answer = json.loads((stdout or "").strip() or "{}")
    except ValueError as exc:
        raise PluginError(
            f"The plugin {manifest.id!r} did not answer with a readable result."
        ) from exc
    result = answer.get("result") if isinstance(answer, dict) else None
    if isinstance(result, dict):
        return result
    return {"status": "ok", "result": result}


def run_command_handler(
    manifest: PluginManifest, *, root: Path, settings: Any = None, context: Any = None
) -> dict[str, Any]:
    """Run the command one plugin declares.

    The command runs in the workspace with the reduced environment the
    plugin system uses, so it never sees a deployment secret, and it is
    bound by the timeout the manifest gives it.  The conversation's
    containment mode decides whether the command runs inside the cage.

    Args:
        manifest: The plugin's manifest.
        root: The workspace the command runs in.
        settings: The deployment settings, which choose the cage.
        context: The calling request's tool context, when there is one.

    Returns:
        The command's result.

    Raises:
        PluginError: When the command cannot run or does not finish in
            time.
    """
    command = str(manifest.handler or "").strip()
    if not command:
        raise PluginError(f"The plugin {manifest.id!r} declares no command to run.")
    program, flag = _command_program()
    argv = _cage_argv([program, flag, command], root=root, settings=settings, context=context)
    if not argv:
        raise PluginError(
            "This host offers no sandbox, so extension code is not run. Install "
            "bubblewrap, or turn extension code off with deepspace_plugin_code_enabled."
        )
    try:
        process = subprocess.Popen(  # noqa: S603 - the command is the plugin's own
            argv,
            cwd=str(root),
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            env=plugin_environment(root),
            text=True,
            start_new_session=True,
        )
    except OSError as exc:
        raise PluginError(f"The plugin {manifest.id!r} could not run its command: {exc}") from exc
    try:
        stdout, stderr = process.communicate(timeout=manifest.handler_timeout_seconds)
    except subprocess.TimeoutExpired as exc:
        _stop_process_group(process)
        with contextlib.suppress(subprocess.TimeoutExpired, ValueError):
            process.communicate(timeout=5)
        raise PluginError(
            f"The plugin {manifest.id!r} did not finish within "
            f"{manifest.handler_timeout_seconds:g} seconds."
        ) from exc
    return _command_result(stdout or "", stderr or "", process.returncode)


def plugin_workspace_root(manifest: PluginManifest, context: Any) -> Path:
    """Return the workspace one plugin's code runs in.

    Args:
        manifest: The plugin's manifest.
        context: The calling request's tool context.

    Returns:
        The workspace root.

    Raises:
        PluginError: When the call has no workspace to run in.
    """
    settings = getattr(context, "settings", None)
    auth = getattr(context, "auth", None)
    tenant_id = getattr(auth, "tenant_id", None)
    user_id = getattr(auth, "user_id", None)
    if settings is None or tenant_id is None or user_id is None:
        raise PluginError(f"The plugin {manifest.id!r} needs the conversation's workspace to run.")
    # The extension runs in the workspace the conversation works in, so the
    # code it runs sees the same files the agent's own tools do.
    chosen = getattr(context, "workspace_root", None)
    if chosen is not None:
        return Path(chosen)
    try:
        return workspace_root_for(settings, tenant_id, user_id)
    except Exception as exc:
        raise PluginError(
            f"The plugin {manifest.id!r} could not find the conversation's workspace."
        ) from exc


def call_plugin_tool(
    manifest: PluginManifest,
    *,
    tool_name: str,
    arguments: dict[str, Any],
    context: Any = None,
    bridge: PluginCommandBridge | None = None,
) -> dict[str, Any]:
    """Run one tool call in a plugin.

    A plugin that declares a workspace Python handler runs in **its own
    process**, inside the deployment's cage, with the reduced environment
    and the timeout the manifest gives it; a plugin that declares a command
    over JSON-RPC runs out of process; a plugin that declares a command
    handler runs its command in the conversation's workspace, in the same
    cage.  A handler that takes the tool context receives the workspace, the
    conversation and the tenant instead, because it no longer shares a
    process with the server.

    The deployment's policy always wins: a plugin whose code the
    deployment refuses does not run.

    Args:
        manifest: The plugin's manifest.
        tool_name: The tool the model called.
        arguments: The tool's arguments.
        context: The calling request's tool context, when there is one.
        bridge: The command bridge to reuse, when the plugin has one.

    Returns:
        The plugin's result.

    Raises:
        PluginError: When the plugin cannot answer.
    """
    if manifest.native_tool is not None:
        raise PluginError(
            f"The native tool {manifest.native_tool!r} must run through the DeepSpace runtime."
        )
    settings = getattr(context, "settings", None)
    if not plugin_code_allowed(manifest, settings):
        raise PluginError("This deployment does not run extension code.")
    if manifest.handler_kind == "command":
        root = plugin_workspace_root(manifest, context)
        return run_command_handler(manifest, root=root, settings=settings, context=context)
    if manifest.command:
        if bridge is not None:
            return bridge.call(tool_name, arguments)
        root = plugin_workspace_root(manifest, context)
        with PluginCommandBridge(manifest, root=root, settings=settings, context=context) as opened:
            return opened.call(tool_name, arguments)
    if manifest.handler:
        if manifest.handler_module:
            # A workspace handler runs in its own process, inside the
            # deployment's cage.
            root = plugin_workspace_root(manifest, context)
            return run_python_handler(
                manifest,
                root=root,
                arguments=arguments,
                settings=settings,
                context=context,
            )
        handler = load_python_handler(manifest.handler)
        result = _invoke_handler(handler, arguments, context)
        if isinstance(result, dict):
            return result
        return {"status": "ok", "result": result}
    raise PluginError(f"The plugin {manifest.id!r} declares no way to run a tool.")


def _invoke_handler(handler: Any, arguments: dict[str, Any], context: Any) -> Any:
    """Call a plugin's Python handler with the arguments it accepts.

    Args:
        handler: The handler.
        arguments: The tool's arguments.
        context: The calling request's tool context, when there is one.

    Returns:
        The handler's result.
    """
    import inspect

    try:
        parameters: Mapping[str, Any] = inspect.signature(handler).parameters
    except (TypeError, ValueError):
        parameters = {}
    if "context" in parameters or len(parameters) >= 2:
        return handler(arguments, context)
    return handler(arguments)


def plugin_tool_specs(
    plugin_ids: tuple[str, ...], *, scope: PluginScope | None = None
) -> list[Any]:
    """Build the native tool specs the enabled plugins offer.

    The specs join the product's own tool registry, so a plugin's tool is
    declared, validated and dispatched exactly like a native one.  The
    manifest a spec runs is looked up when the call runs, so a plugin the
    conversation's workspace holds answers with its own manifest.

    Args:
        plugin_ids: The plugins the conversation runs.
        scope: The conversation's plugin scope, when the caller has one.

    Returns:
        The specs, in the order the plugins were enabled.
    """
    from app.deepspace.services.tools._base import NativeToolSpec, define_native_tool

    specs: list[NativeToolSpec] = []
    for plugin_id in plugin_ids:
        found = scope.get(plugin_id) if scope is not None else plugin_registry().get(plugin_id)
        if found is None:
            continue
        manifest: PluginManifest = found
        # Native adapters select an existing registry entry.  The native
        # package already contributes its typed validator and real handler;
        # creating a second plugin spec would bypass that execution path.
        if manifest.native_tool is not None:
            continue
        for tool in manifest.tools:
            arguments_model = _plugin_arguments_model(tool)

            async def handler(
                arguments: dict[str, Any],
                context: Any,
                _plugin_id: str = plugin_id,
                _manifest: PluginManifest = manifest,
                _tool_name: str = tool.name,
            ) -> dict[str, Any]:
                resolved = resolve_plugin_manifest(_plugin_id, context=context, scope=scope)
                try:
                    return call_plugin_tool(
                        resolved or _manifest,
                        tool_name=_tool_name,
                        arguments=arguments,
                        context=context,
                    )
                except PluginError as exc:
                    return {"status": "error", "message": str(exc)}

            specs.append(
                define_native_tool(
                    name=tool.name,
                    description=tool.description,
                    properties=dict(tool.parameters.get("properties") or {}),
                    arguments_model=arguments_model,
                    mode=tool.mode,
                    handler=handler,
                    required=tuple(tool.parameters.get("required") or ()),
                )
            )
    return specs


def workspace_plugin_tool_specs(*, settings: Any, tenant_id: Any, user_id: Any) -> list[Any]:
    """Build the tool specs the conversation's own workspace plugins offer.

    A workspace plugin belongs to one conversation, so its tools are not
    part of the process-wide tool registry.  The caller adds these specs
    to the catalogue it offers the model for that conversation.

    Args:
        settings: The deployment settings in force.
        tenant_id: The owning tenant.
        user_id: The owning user.

    Returns:
        The specs the workspace's plugins offer.
    """
    scope = conversation_plugin_scope(settings, tenant_id=tenant_id, user_id=user_id)
    return plugin_tool_specs(
        tuple(manifest.id for manifest in scope.workspace),
        scope=scope,
    )


def plugin_tool_handler(tool_name: str, *, context: Any) -> Any:
    """Return the handler of one plugin tool.

    The handler answers for a tool the conversation's own workspace
    plugin offers, so the dispatcher can run a tool that is not part of
    the process-wide tool registry.

    Args:
        tool_name: The tool the model called.
        context: The calling request's tool context.

    Returns:
        The handler, or None when no plugin offers the tool.
    """
    settings = getattr(context, "settings", None)
    auth = getattr(context, "auth", None)
    if settings is None or auth is None:
        return None
    tenant_id = getattr(auth, "tenant_id", None)
    user_id = getattr(auth, "user_id", None)
    scope = conversation_plugin_scope(settings, tenant_id=tenant_id, user_id=user_id)
    specs = plugin_tool_specs(
        tuple(manifest.id for manifest in scope.workspace),
        scope=scope,
    )
    for spec in specs:
        if spec.name == tool_name:
            return spec.handler
    return None


def _plugin_arguments_model(tool: PluginTool) -> type:
    """Build the argument model one plugin tool validates against.

    The model accepts the tool's declared properties and refuses anything
    else, so a plugin's tool has the same argument discipline as a native
    one.

    Args:
        tool: The tool.

    Returns:
        The model class.
    """
    from pydantic import ConfigDict, Field, create_model

    from app.deepspace.services.permissions.tool_registry import ToolArguments

    properties = dict(tool.parameters.get("properties") or {})
    required = tuple(tool.parameters.get("required") or ())
    fields: dict[str, Any] = {}
    for name, schema in properties.items():
        if not isinstance(schema, dict):
            schema = {}
        field_type: Any = str
        json_type = str(schema.get("type") or "string")
        if json_type == "integer":
            field_type = int
        elif json_type == "number":
            field_type = float
        elif json_type == "boolean":
            field_type = bool
        elif json_type == "array":
            field_type = list
        elif json_type == "object":
            field_type = dict
        description = str(schema.get("description") or "")
        if name in required:
            fields[name] = (field_type, Field(description=description))
        else:
            fields[name] = (field_type | None, Field(default=None, description=description))
    model = create_model(
        f"{_snake(tool.name)}__arguments",
        __base__=ToolArguments,
        __config__=ConfigDict(extra="forbid"),
        **fields,
    )
    return model


def _snake(name: str) -> str:
    """Return one tool name in the form a model class may use.

    Args:
        name: The tool name.

    Returns:
        The snake-cased name.
    """
    return "".join(character if character.isalnum() else "_" for character in name).lower()


def _plugin_runtime_entry(
    manifest: PluginManifest,
    *,
    deployment_enabled: bool,
    available: bool | None = None,
) -> dict[str, Any]:
    """Build the bounded, non-path inventory record for one plugin.

    Args:
        manifest: The plugin to describe.
        deployment_enabled: Whether the deployment offers the plugin.
        available: Whether a preset can expose one of its tools, when this is
            a preset-scoped record.

    Returns:
        The inventory record.
    """
    entry: dict[str, Any] = {
        "id": manifest.id,
        "name": manifest.name,
        "version": manifest.version,
        "description": manifest.description,
        "source": manifest.source,
        "tools": [
            {
                "name": tool.name,
                "description": tool.description,
                "mode": tool.mode,
            }
            for tool in manifest.tools
        ],
        "enabled_by_default": manifest.enabled_by_default,
        "deployment_enabled": deployment_enabled,
        "has_behaviour": bool(manifest.native_tool or manifest.handler or manifest.command),
        "handler_kind": manifest.handler_kind,
        "native_tool": manifest.native_tool,
        "has_guidance": bool(manifest.guidance),
        "settings": sorted(manifest.settings),
    }
    if available is not None:
        entry["available"] = available and deployment_enabled
    return entry


def _plugin_available_for_preset(manifest: PluginManifest, preset: Any) -> bool:
    """Report whether a preset can expose one plugin's tools.

    A preset with no allowlist permits the deployment's complete tool
    catalogue.  A guidance-only plugin is visible in every preset; a plugin
    with tools is session-available when at least one of those tools is in the
    preset's allowlist.

    Args:
        manifest: The plugin to inspect.
        preset: The resolved preset.

    Returns:
        Whether the plugin can contribute to a session using the preset.
    """
    allowlist = getattr(preset, "tool_allowlist", None)
    if allowlist is None or not manifest.tools:
        return True
    allowed = set(allowlist)
    return any(tool.name in allowed for tool in manifest.tools)


def plugin_runtime_summary(
    settings: Any = None,
    custom_presets: list[tuple[Any, dict[str, Any]]] | None = None,
    custom_settings: Mapping[str, Any] | None = None,
    default_preset: str | None = None,
) -> dict[str, Any]:
    """Summarize the core runtime, extensions, tools, and preset availability.

    Args:
        settings: The deployment settings, used to resolve the default
            preset and whether the plugin system is enabled.
        custom_presets: Saved user presets and their persisted settings, when
            the caller is an authenticated user-facing inventory route.
        custom_settings: The authenticated user's saved settings for the
            built-in Custom mode, when available.
        default_preset: The authenticated user's selected default, or None
            to use the deployment default.

    Returns:
        The summary a settings route reports.
    """
    from app.deepspace.services.plugins import core as _pm

    registry = _pm.plugin_registry()
    manifests = registry.known()
    deployment_plugins_enabled = bool(getattr(settings, "deepspace_plugins_enabled", True))
    global_entries = [
        _plugin_runtime_entry(
            manifest,
            deployment_enabled=registry.enabled(manifest.id) and deployment_plugins_enabled,
        )
        for manifest in manifests
    ]

    # Keep the dependency local: the preset catalogue imports the native tool
    # package, which imports the plugin catalogue during application startup.
    from app.deepspace.services.plugins.presets import (
        CUSTOM_PRESET_ID,
        list_presets,
        resolve_preset,
    )

    deployment_default = str(getattr(settings, "deepspace_default_preset", "") or "standard")
    selected_default = str(default_preset or deployment_default)
    session_presets: list[dict[str, Any]] = []
    available_in: dict[str, list[str]] = {manifest.id: [] for manifest in manifests}
    preset_entries: list[tuple[Any, Mapping[str, Any] | None]] = [
        (
            preset,
            custom_settings if preset.id == CUSTOM_PRESET_ID else None,
        )
        for preset in list_presets()
    ]
    preset_entries.extend(custom_presets or [])
    for preset, custom_settings in preset_entries:
        resolved = resolve_preset(
            preset.id,
            settings=settings,
            custom_settings=custom_settings,
        )
        rows: list[dict[str, Any]] = []
        for manifest in manifests:
            available = _plugin_available_for_preset(manifest, resolved)
            if not available:
                continue
            available_in[manifest.id].append(preset.id)
            rows.append(
                _plugin_runtime_entry(
                    manifest,
                    deployment_enabled=registry.enabled(manifest.id) and deployment_plugins_enabled,
                    available=available,
                )
            )
        preset_tool_names = sorted(
            {
                tool["name"]
                for row in rows
                if row["deployment_enabled"] and row.get("available", False)
                for tool in row["tools"]
            }
        )
        enabled_plugin_count = sum(1 for row in rows if row["deployment_enabled"])
        session_presets.append(
            {
                "id": preset.id,
                "name": preset.name,
                "description": preset.description,
                "is_default": preset.id == selected_default,
                "plugins": rows,
                "plugin_count": len(rows),
                "enabled_plugin_count": enabled_plugin_count,
                "tools": preset_tool_names,
                "tool_count": len(preset_tool_names),
                "ptc_enabled": resolved.ptc_enabled,
                "sandbox_mode": resolved.sandbox_mode,
                "reasoning_effort": resolved.reasoning_effort,
                "subagent_max_depth": resolved.subagent_max_depth,
                "plan_mode_by_default": resolved.plan_mode_by_default,
                "spill_threshold_chars": resolved.spill_threshold_chars,
            }
        )

    for entry, manifest in zip(global_entries, manifests, strict=True):
        entry["available_in_presets"] = available_in[manifest.id]

    from app.deepspace.services.plugins.presets import COMPATIBILITY_TOOL_NAMES, native_tool_names
    from app.deepspace.services.tools import NATIVE_TOOL_SPECS

    native_catalogue: list[dict[str, Any]] = []
    category_counts: dict[tuple[str, str], int] = {}
    for spec in NATIVE_TOOL_SPECS:
        cat_id, cat_label = categorize_native_tool(spec.name)
        category_counts[(cat_id, cat_label)] = category_counts.get((cat_id, cat_label), 0) + 1
        definition = getattr(spec, "definition", None)
        description = ""
        if isinstance(definition, dict):
            fn = definition.get("function")
            if isinstance(fn, dict):
                description = str(fn.get("description") or "")
        else:
            fn = getattr(definition, "function", None)
            description = str(getattr(fn, "description", "") or "")
        native_catalogue.append(
            {
                "name": spec.name,
                "description": description,
                "mode": str(spec.mode),
                "category_id": cat_id,
                "category_label": cat_label,
                "concurrency_safe": bool(spec.concurrency_safe),
            }
        )
    native_catalogue.sort(key=lambda item: (item["category_label"], item["name"]))
    native_tool_categories = [
        {"id": cat_id, "label": cat_label, "count": count}
        for (cat_id, cat_label), count in sorted(
            category_counts.items(), key=lambda pair: pair[0][1]
        )
    ]

    registered_tool_names = sorted({tool.name for manifest in manifests for tool in manifest.tools})
    native_names = set(native_tool_names())
    compatibility_names = set(COMPATIBILITY_TOOL_NAMES)
    registered_tools = set(registered_tool_names)
    counts = {
        "extensions": len(global_entries),
        "enabled_extensions": sum(1 for entry in global_entries if entry["deployment_enabled"]),
        "tools": len(registered_tool_names),
        "native_tools": len(registered_tools & native_names),
        "all_native_tools": len(native_catalogue),
        "compatibility_tools": len(registered_tools & compatibility_names),
        "extension_tools": len(registered_tools - native_names - compatibility_names),
    }

    return {
        # ``plugins`` remains for existing callers; the named planes are the
        # settings UI's stable discovery surface.
        "plugins": global_entries,
        "global_plugins": global_entries,
        "session_presets": session_presets,
        "core_runtime": [
            {"id": component_id, "name": name, "description": description}
            for component_id, name, description in CORE_RUNTIME_COMPONENTS
        ],
        "native_tools_catalogue": native_catalogue,
        "native_tool_categories": native_tool_categories,
        "counts": counts,
        "default_preset": selected_default,
        "plugins_enabled": deployment_plugins_enabled,
        "errors": registry.errors(),
        "python": sys.version_info[:2] >= (3, 11),
    }
