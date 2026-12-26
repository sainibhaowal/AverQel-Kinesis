"""Transparent ``machine:~/path`` parsing and remote execution routing for DeepSpace.

Allows file and shell tools to target paired remote machines or reviewed SSH
hosts using ``<machine>:<path>`` syntax (for example ``gpu-box:~/repo/main.py``)
without weakening local workspace containment for normal paths.
"""

from __future__ import annotations

import json
import re
import urllib.error
import urllib.request
from dataclasses import dataclass
from typing import Any

from app.deepspace.services.remote.pairing import PairedMachine, get_pairing_service
from app.deepspace.services.tools._base import ToolContext

__all__ = [
    "MachinePathTarget",
    "MachineResolutionError",
    "parse_machine_path",
    "remote_fs_delete",
    "remote_fs_read",
    "remote_fs_write",
    "remote_shell_run",
    "resolve_machine_target",
]

# Require 2+ chars before ':' so Windows drive letters (C:\...) and single-char
# prefixes are never misclassified as remote machines, and reject URL schemes.
_MACHINE_PREFIX_RE = re.compile(r"^([A-Za-z0-9][A-Za-z0-9._-]{1,63}):(.*)$")
_URL_SCHEMES = frozenset({"http", "https", "ftp", "ftps", "file", "ws", "wss", "averqel", "ssh"})


class MachineResolutionError(ValueError):
    """Raised when a ``machine:~/path`` target cannot be resolved or reached."""


@dataclass(frozen=True, slots=True)
class MachinePathTarget:
    machine: str
    path: str


def parse_machine_path(raw: str | None) -> MachinePathTarget | None:
    """Parse ``<machine>:<path>`` if present, else return ``None``."""
    if not raw or not isinstance(raw, str):
        return None
    text = raw.strip()
    match = _MACHINE_PREFIX_RE.match(text)
    if not match:
        return None
    machine = match.group(1)
    rest = match.group(2)
    if machine.lower() in _URL_SCHEMES or rest.startswith("//"):
        return None
    if not rest:
        raise MachineResolutionError(
            f"Remote machine target '{machine}:' must include a path (e.g. '{machine}:~/')."
        )
    return MachinePathTarget(machine=machine, path=rest)


def _normalize_remote_subpath(raw_path: str) -> str:
    cleaned = raw_path.strip()
    if cleaned.startswith("~/"):
        cleaned = cleaned[2:]
    elif cleaned == "~":
        cleaned = "."
    cleaned = cleaned.lstrip("/")
    return cleaned or "."


def _find_ssh_host(machine: str, context: ToolContext) -> Any:
    db = getattr(context, "db", None)
    if db is None:
        return None
    from app.deepspace.services.remote.ssh import SshHostStore

    for host in SshHostStore(db).list(
        tenant_id=context.auth.tenant_id,
        user_id=context.auth.user_id,
    ):
        if host.name == machine and host.enabled:
            return host
    return None


def resolve_machine_target(
    machine: str,
    context: ToolContext,
) -> tuple[str, Any]:
    """Resolve ``machine`` to a paired remote machine or reviewed SSH host."""
    paired = get_pairing_service().get_machine(
        tenant_id=str(context.auth.tenant_id),
        user_id=str(context.auth.user_id),
        name_or_id=machine,
    )
    if paired is not None:
        return ("paired", paired)

    ssh_host = _find_ssh_host(machine, context)
    if ssh_host is not None:
        return ("ssh", ssh_host)

    raise MachineResolutionError(
        f"Unknown remote machine '{machine}'. Pair it with `deepspace pair` or add it to reviewed SSH hosts."
    )


def _tunnel_request(
    paired: PairedMachine,
    route: str,
    payload: dict[str, Any],
    *,
    timeout: float = 60.0,
) -> dict[str, Any]:
    if not paired.tunnel_url:
        raise MachineResolutionError(
            f"Paired machine '{paired.name}' has no tunnel_url configured for remote routing."
        )
    url = f"{paired.tunnel_url.rstrip('/')}{route}"
    if not (url.startswith("https://") or url.startswith("http://")):
        raise MachineResolutionError("Tunnel URL must use http:// or https://.")
    body = json.dumps(payload).encode("utf-8")
    headers: dict[str, str] = {
        "Content-Type": "application/json",
        "Accept": "application/json",
        "X-DeepSpace-Machine-Id": paired.id,
    }
    if paired.remote_token:
        headers["Authorization"] = f"Bearer {paired.remote_token}"
    req = urllib.request.Request(
        url,
        data=body,
        method="POST",
        headers=headers,
    )
    try:
        with urllib.request.urlopen(
            req, timeout=timeout
        ) as resp:  # nosec B310 - scheme validated above
            data = json.loads(resp.read().decode("utf-8"))
            return data if isinstance(data, dict) else {"result": data}
    except urllib.error.HTTPError as exc:
        detail = exc.read().decode("utf-8", errors="replace")
        raise MachineResolutionError(
            f"Remote machine '{paired.name}' returned HTTP {exc.code}: {detail}"
        ) from exc
    except (urllib.error.URLError, OSError, json.JSONDecodeError) as exc:
        raise MachineResolutionError(
            f"Could not reach paired machine '{paired.name}' at {paired.tunnel_url}: {exc}"
        ) from exc


async def remote_fs_read(target: MachinePathTarget, context: ToolContext) -> dict[str, Any]:
    """Read a file or directory on a paired machine or reviewed SSH host."""
    kind, obj = resolve_machine_target(target.machine, context)
    subpath = _normalize_remote_subpath(target.path)
    if kind == "paired":
        result = _tunnel_request(
            obj,
            "/api/v1/deepspace/pairing/proxy/fs/read",
            {"path": subpath},
        )
        result.setdefault("machine", target.machine)
        return result

    from app.deepspace.services.tools.runtime.ssh_fs import _ssh_fs_read

    result = await _ssh_fs_read({"host": obj.name, "path": subpath}, context)
    result["machine"] = target.machine
    return result


async def remote_fs_write(
    target: MachinePathTarget,
    content: str,
    context: ToolContext,
) -> dict[str, Any]:
    """Write a file on a paired machine or reviewed SSH host."""
    kind, obj = resolve_machine_target(target.machine, context)
    subpath = _normalize_remote_subpath(target.path)
    if kind == "paired":
        result = _tunnel_request(
            obj,
            "/api/v1/deepspace/pairing/proxy/fs/write",
            {"path": subpath, "content": content},
        )
        result.setdefault("machine", target.machine)
        return result

    from app.deepspace.services.tools.runtime.ssh_fs import _ssh_fs_write

    result = await _ssh_fs_write({"host": obj.name, "path": subpath, "content": content}, context)
    result["machine"] = target.machine
    return result


async def remote_fs_delete(target: MachinePathTarget, context: ToolContext) -> dict[str, Any]:
    """Delete a file on a paired machine or reviewed SSH host."""
    kind, obj = resolve_machine_target(target.machine, context)
    subpath = _normalize_remote_subpath(target.path)
    if kind == "paired":
        result = _tunnel_request(
            obj,
            "/api/v1/deepspace/pairing/proxy/fs/delete",
            {"path": subpath},
        )
        result.setdefault("machine", target.machine)
        return result

    from app.deepspace.services.tools.runtime.ssh_fs import _ssh_fs_delete

    result = await _ssh_fs_delete({"host": obj.name, "path": subpath}, context)
    result["machine"] = target.machine
    return result


async def remote_shell_run(
    target: MachinePathTarget,
    command: str,
    context: ToolContext,
    *,
    timeout_seconds: int = 60,
) -> dict[str, Any]:
    """Execute a shell command on a paired machine or reviewed SSH host."""
    kind, obj = resolve_machine_target(target.machine, context)
    subpath = _normalize_remote_subpath(target.path)
    if kind == "paired":
        result = _tunnel_request(
            obj,
            "/api/v1/deepspace/pairing/proxy/shell",
            {"cwd": subpath, "command": command, "timeout_seconds": timeout_seconds},
            timeout=float(timeout_seconds) + 10.0,
        )
        result.setdefault("machine", target.machine)
        return result

    from app.deepspace.services.tools.runtime.ssh import _ssh_run

    wrapped_cmd = command if subpath == "." else f"cd -- {json.dumps(subpath)} && {command}"
    result = await _ssh_run(
        {"host": obj.name, "command": wrapped_cmd, "timeout_seconds": timeout_seconds},
        context,
    )
    result["machine"] = target.machine
    return result
