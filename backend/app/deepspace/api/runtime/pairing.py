"""API routes for DeepSpace one-time server pairing and remote machines."""

from __future__ import annotations

import uuid
from types import SimpleNamespace
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Request

from app.auth.dependencies import AuthContext, get_auth_context
from app.auth.rbac import require_permissions
from app.core.config import get_settings
from app.deepspace.services.remote.pairing import PairedMachine, PairingError, get_pairing_service
from app.deepspace.services.tools._base import ToolContext
from app.deepspace.services.tools.fs.operations import _fs_delete, _fs_read, _fs_write
from app.deepspace.services.tools.runtime.shell import _run_shell
from app.deepspace.services.workspace.core.workspace_root import workspace_root_for

router = APIRouter(prefix="/deepspace/pairing", tags=["deepspace-pairing"])


def _require_authenticated_machine(request: Request) -> PairedMachine:
    machine_id = request.headers.get("X-DeepSpace-Machine-Id", "").strip()
    auth_header = request.headers.get("Authorization", "").strip()
    token = auth_header[7:].strip() if auth_header.lower().startswith("bearer ") else ""
    machine = get_pairing_service().authenticate_machine(machine_id=machine_id, token=token)
    if machine is None:
        raise HTTPException(
            status_code=401,
            detail="Invalid or unauthorized paired machine credentials.",
        )
    return machine


def _machine_tool_context(machine: PairedMachine) -> ToolContext:
    settings = get_settings()
    try:
        tenant_uuid = uuid.UUID(machine.tenant_id)
    except ValueError:
        tenant_uuid = uuid.uuid5(uuid.NAMESPACE_DNS, machine.tenant_id)
    try:
        user_uuid = uuid.UUID(machine.user_id)
    except ValueError:
        user_uuid = uuid.uuid5(uuid.NAMESPACE_DNS, machine.user_id)
    auth = SimpleNamespace(tenant_id=tenant_uuid, user_id=user_uuid)
    ws_root = workspace_root_for(settings, tenant_uuid, user_uuid)
    return ToolContext(
        auth=auth,  # type: ignore[arg-type]
        db=None,
        settings=settings,
        conversation_id=uuid.uuid5(uuid.NAMESPACE_DNS, f"machine:{machine.id}"),
        task_store=None,
        tool_result_store=None,
        provider_registry=None,
        workspace_root=ws_root,
    )


@router.post("/issue", dependencies=[Depends(require_permissions("queries:run"))])
def issue_pairing_code(
    payload: dict[str, Any] | None = None,
    auth: AuthContext = Depends(get_auth_context),
) -> dict[str, Any]:
    """Issue a short-lived, single-use pairing code for linking a remote client or tunnel."""
    body = payload or {}
    tunnel_url = body.get("tunnel_url")
    try:
        return get_pairing_service().issue(
            tenant_id=str(auth.tenant_id),
            user_id=str(auth.user_id),
            tunnel_url=str(tunnel_url) if tunnel_url is not None else None,
        )
    except PairingError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.post("/consume")
def consume_pairing_code(payload: dict[str, Any]) -> dict[str, Any]:
    """Consume a single-use pairing code and register the paired machine."""
    code = str(payload.get("code") or "")
    name = str(payload.get("name") or "")
    tunnel_url = payload.get("tunnel_url")
    try:
        return get_pairing_service().consume(
            code=code,
            name=name,
            tunnel_url=str(tunnel_url) if tunnel_url is not None else None,
        )
    except PairingError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@router.get("/machines", dependencies=[Depends(require_permissions("queries:run"))])
def list_paired_machines(
    auth: AuthContext = Depends(get_auth_context),
) -> dict[str, Any]:
    """List paired remote machines owned by the caller."""
    machines = get_pairing_service().list_machines(
        tenant_id=str(auth.tenant_id),
        user_id=str(auth.user_id),
    )
    return {"machines": machines}


@router.post(
    "/machines", dependencies=[Depends(require_permissions("queries:run"))], status_code=201
)
def register_paired_machine(
    payload: dict[str, Any],
    auth: AuthContext = Depends(get_auth_context),
) -> dict[str, Any]:
    """Directly register or update a paired remote machine tunnel."""
    name = str(payload.get("name") or "")
    tunnel_url = str(payload.get("tunnel_url") or "")
    token = payload.get("token")
    try:
        machine = get_pairing_service().register_machine(
            tenant_id=str(auth.tenant_id),
            user_id=str(auth.user_id),
            name=name,
            tunnel_url=tunnel_url,
            token=str(token) if token is not None else None,
        )
    except PairingError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return {"machine": machine}


@router.delete("/machines/{machine_id}", dependencies=[Depends(require_permissions("queries:run"))])
def delete_paired_machine(
    machine_id: str,
    auth: AuthContext = Depends(get_auth_context),
) -> dict[str, Any]:
    """Remove a paired remote machine owned by the caller."""
    removed = get_pairing_service().remove_machine(
        tenant_id=str(auth.tenant_id),
        user_id=str(auth.user_id),
        name_or_id=machine_id,
    )
    if not removed:
        raise HTTPException(status_code=404, detail="Paired machine not found.")
    return {"removed": True, "machine": machine_id}


@router.post("/proxy/fs/read")
async def proxy_fs_read(payload: dict[str, Any], request: Request) -> dict[str, Any]:
    """Execute a workspace-contained file read on behalf of an authenticated paired machine."""
    machine = _require_authenticated_machine(request)
    ctx = _machine_tool_context(machine)
    return await _fs_read({"path": str(payload.get("path") or ".")}, ctx)


@router.post("/proxy/fs/write")
async def proxy_fs_write(payload: dict[str, Any], request: Request) -> dict[str, Any]:
    """Execute a workspace-contained file write on behalf of an authenticated paired machine."""
    machine = _require_authenticated_machine(request)
    ctx = _machine_tool_context(machine)
    return await _fs_write(
        {"path": str(payload.get("path") or ""), "content": str(payload.get("content") or "")},
        ctx,
    )


@router.post("/proxy/fs/delete")
async def proxy_fs_delete(payload: dict[str, Any], request: Request) -> dict[str, Any]:
    """Execute a workspace-contained file delete on behalf of an authenticated paired machine."""
    machine = _require_authenticated_machine(request)
    ctx = _machine_tool_context(machine)
    return await _fs_delete({"path": str(payload.get("path") or "")}, ctx)


@router.post("/proxy/shell")
async def proxy_shell_run(payload: dict[str, Any], request: Request) -> dict[str, Any]:
    """Execute a workspace-contained shell command on behalf of an authenticated paired machine."""
    machine = _require_authenticated_machine(request)
    ctx = _machine_tool_context(machine)
    return await _run_shell(
        kind="bash",
        arguments={
            "command": str(payload.get("command") or ""),
            "cwd": str(payload.get("cwd") or "."),
            "timeout_seconds": int(payload.get("timeout_seconds") or 60),
        },
        context=ctx,
    )
