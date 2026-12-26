"""Remote paired machine discovery tool for DeepSpace."""

from __future__ import annotations

from typing import Any

from app.deepspace.services.permissions.tool_registry import ToolArguments
from app.deepspace.services.remote.pairing import get_pairing_service
from app.deepspace.services.tools._base import (
    NativeToolSpec,
    ToolContext,
    define_native_tool,
)

__all__ = ["MACHINE_TOOLS", "MachineListArguments"]


class MachineListArguments(ToolArguments):
    """List paired remote machines and reviewed SSH hosts."""


async def _machine_list(
    _arguments: dict[str, Any],
    context: ToolContext,
) -> dict[str, Any]:
    paired = get_pairing_service().list_machines(
        tenant_id=str(context.auth.tenant_id),
        user_id=str(context.auth.user_id),
    )
    ssh_hosts: list[dict[str, Any]] = []
    db = getattr(context, "db", None)
    if db is not None:
        from app.deepspace.services.remote.ssh import SshHostStore, host_summary

        ssh_hosts = [
            host_summary(host)
            for host in SshHostStore(db).list(
                tenant_id=context.auth.tenant_id,
                user_id=context.auth.user_id,
            )
            if host.enabled
        ]
    return {
        "paired_machines": paired,
        "ssh_hosts": ssh_hosts,
        "path_syntax": "Use '<machine>:~/path' in fs_read, fs_write, fs_delete, or bash cwd.",
    }


MACHINE_TOOLS: tuple[NativeToolSpec, ...] = (
    define_native_tool(
        name="machine_list",
        description=(
            "List paired remote machines and reviewed SSH hosts available for "
            "'<machine>:~/path' transparent file and shell routing."
        ),
        properties={},
        arguments_model=MachineListArguments,
        mode="read",
        handler=_machine_list,
        concurrency_safe=True,
    ),
)
