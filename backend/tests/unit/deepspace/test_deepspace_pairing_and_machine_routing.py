"""Unit tests for DeepSpace server pairing and transparent machine:~/path routing."""

from __future__ import annotations

import base64
import json
import uuid
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import pytest

from app.core.config import Settings
from app.deepspace.services.remote.machine_router import (
    MachineResolutionError,
    parse_machine_path,
)
from app.deepspace.services.remote.pairing import PairingError, ServerPairingService
from app.deepspace.services.tools import NATIVE_TOOL_DEFINITIONS, NATIVE_TOOL_HANDLERS
from app.deepspace.services.tools._base import ToolContext
from app.deepspace.services.tools.fs.operations import _fs_read
from app.deepspace.services.tools.runtime.shell import _run_shell
from app.providers.services.management.provider_secret_crypto import ProviderSecretCrypto

pytestmark = pytest.mark.unit_no_db


def _test_crypto() -> ProviderSecretCrypto:
    settings = Settings(
        provider_secret_active_kid="test-kid",
        provider_secret_keyring_json=json.dumps(
            {"test-kid": base64.urlsafe_b64encode(b"\x01" * 32).decode("ascii")}
        ),
    )
    return ProviderSecretCrypto(settings)


def _make_context(tmp_path: Path) -> ToolContext:
    tenant_id = uuid.uuid4()
    user_id = uuid.uuid4()
    auth = SimpleNamespace(tenant_id=tenant_id, user_id=user_id)
    settings = SimpleNamespace(
        deepspace_shell_enabled=True,
        deepspace_shell_timeout_seconds=30,
    )
    return ToolContext(
        auth=auth,  # type: ignore[arg-type]
        db=None,
        settings=settings,  # type: ignore[arg-type]
        conversation_id=uuid.uuid4(),
        task_store=None,  # type: ignore[arg-type]
        tool_result_store=None,  # type: ignore[arg-type]
        provider_registry=None,  # type: ignore[arg-type]
        workspace_root=tmp_path,
    )


def test_pairing_issue_consume_single_use_and_tenant_isolation(tmp_path: Path) -> None:
    svc = ServerPairingService(home_dir=tmp_path, ttl_seconds=60)
    issued = svc.issue(tenant_id="t1", user_id="u1", tunnel_url="https://box.example.com")
    assert issued["expires_in"] == 60
    assert issued["code"]

    consumed = svc.consume(code=issued["code"], name="gpu-box")
    assert consumed["machine"]["name"] == "gpu-box"
    assert consumed["machine"]["tunnel_url"] == "https://box.example.com"
    assert consumed["token"]

    # Single-use: second consume must fail.
    with pytest.raises(PairingError):
        svc.consume(code=issued["code"], name="gpu-box-2")

    # Tenant/user isolation: u1 sees it, u2 and t2 do not.
    assert len(svc.list_machines(tenant_id="t1", user_id="u1")) == 1
    assert svc.list_machines(tenant_id="t1", user_id="u2") == []
    assert svc.list_machines(tenant_id="t2", user_id="u1") == []
    assert svc.remove_machine(tenant_id="t1", user_id="u2", name_or_id="gpu-box") is False
    assert svc.remove_machine(tenant_id="t1", user_id="u1", name_or_id="gpu-box") is True
    assert svc.list_machines(tenant_id="t1", user_id="u1") == []


def test_pairing_rejects_invalid_tunnel_urls(tmp_path: Path) -> None:
    svc = ServerPairingService(home_dir=tmp_path)
    with pytest.raises(PairingError):
        svc.issue(tenant_id="t1", user_id="u1", tunnel_url="ftp://example.com")
    with pytest.raises(PairingError):
        svc.issue(tenant_id="t1", user_id="u1", tunnel_url="https://user:pass@example.com")


def test_directly_registered_remote_token_is_encrypted_at_rest(tmp_path: Path) -> None:
    crypto = _test_crypto()
    svc = ServerPairingService(home_dir=tmp_path, crypto=crypto)
    svc.register_machine(
        tenant_id="t1",
        user_id="u1",
        name="gpu-box",
        tunnel_url="https://gpu-box.example.com",
        token="remote-secret-token",
    )

    machine_file = tmp_path / "deepspace_machines" / "t1.json"
    serialized = machine_file.read_text(encoding="utf-8")
    assert "remote-secret-token" not in serialized
    stored = json.loads(serialized)[0]
    assert stored["remote_token_ciphertext"]
    assert stored["remote_token_nonce"]
    assert stored["remote_token_kid"] == "test-kid"

    reloaded = ServerPairingService(home_dir=tmp_path, crypto=crypto)
    machines = reloaded._load_machines("t1")
    assert len(machines) == 1
    assert machines[0].remote_token == "remote-secret-token"


def test_parse_machine_path_ignores_windows_drives_and_urls() -> None:
    assert parse_machine_path(r"C:\Users\dev\file.py") is None
    assert parse_machine_path("D:/repo/app.py") is None
    assert parse_machine_path("https://example.com/path") is None
    assert parse_machine_path("relative/path.py") is None

    parsed = parse_machine_path("gpu-box:~/repo/main.py")
    assert parsed is not None
    assert parsed.machine == "gpu-box"
    assert parsed.path == "~/repo/main.py"

    with pytest.raises(MachineResolutionError):
        parse_machine_path("gpu-box:")


@pytest.mark.asyncio
async def test_machine_list_tool_and_fs_shell_transparent_routing(tmp_path: Path) -> None:
    assert any(d.get("function", {}).get("name") == "machine_list" for d in NATIVE_TOOL_DEFINITIONS)
    assert "machine_list" in NATIVE_TOOL_HANDLERS

    svc = ServerPairingService(home_dir=tmp_path)
    ctx = _make_context(tmp_path)
    svc.register_machine(
        tenant_id=str(ctx.auth.tenant_id),
        user_id=str(ctx.auth.user_id),
        name="gpu-box",
        tunnel_url="https://gpu-box.example.com",
    )

    with (
        patch("app.deepspace.services.tools.runtime.machine.get_pairing_service", return_value=svc),
        patch("app.deepspace.services.remote.machine_router.get_pairing_service", return_value=svc),
        patch(
            "app.deepspace.services.remote.machine_router._tunnel_request",
            side_effect=[
                {"status": "ok", "content": "print('remote')"},
                {"status": "ok", "stdout": "ok\n", "exit_code": 0},
            ],
        ) as mock_tunnel,
    ):
        listed = await NATIVE_TOOL_HANDLERS["machine_list"]({}, ctx)
        assert len(listed["paired_machines"]) == 1
        assert listed["paired_machines"][0]["name"] == "gpu-box"

        read_res = await _fs_read({"path": "gpu-box:~/app.py"}, ctx)
        assert read_res["status"] == "ok"
        assert read_res["machine"] == "gpu-box"
        assert read_res["content"] == "print('remote')"

        shell_res = await _run_shell(
            kind="bash",
            arguments={"command": "echo ok", "cwd": "gpu-box:~/repo"},
            context=ctx,
        )
        assert shell_res["status"] == "ok"
        assert shell_res["machine"] == "gpu-box"
        assert mock_tunnel.call_count == 2

        unknown_res = await _fs_read({"path": "unknown-box:~/app.py"}, ctx)
        assert unknown_res["status"] == "error"
        assert unknown_res["error_code"] == "MACHINE_ERROR"


def test_pairing_api_and_machine_proxy_end_to_end(tmp_path: Path) -> None:
    from fastapi import FastAPI
    from fastapi.testclient import TestClient

    from app.auth.dependencies import get_auth_context
    from app.deepspace.api.runtime.pairing import router as pairing_router

    app = FastAPI()
    app.include_router(pairing_router, prefix="/api/v1")

    tenant_id = uuid.uuid4()
    user_id = uuid.uuid4()
    fake_auth = SimpleNamespace(
        tenant_id=tenant_id,
        user_id=user_id,
        roles=frozenset(),
        permissions={"queries:run"},
    )
    app.dependency_overrides[get_auth_context] = lambda: fake_auth

    svc = ServerPairingService(home_dir=tmp_path)
    ws_dir = tmp_path / "remote_ws"
    ws_dir.mkdir(parents=True, exist_ok=True)

    with (
        patch("app.deepspace.api.runtime.pairing.get_pairing_service", return_value=svc),
        patch("app.deepspace.api.runtime.pairing.workspace_root_for", return_value=ws_dir),
    ):
        client = TestClient(app)

        # 1. Issue pairing code
        issue_resp = client.post(
            "/api/v1/deepspace/pairing/issue",
            json={"tunnel_url": "https://remote.example.com"},
        )
        assert issue_resp.status_code == 200
        code = issue_resp.json()["code"]

        # 2. Consume pairing code
        consume_resp = client.post(
            "/api/v1/deepspace/pairing/consume",
            json={"code": code, "name": "remote-dev"},
        )
        assert consume_resp.status_code == 200
        machine_id = consume_resp.json()["machine"]["id"]
        token = consume_resp.json()["token"]

        # 3. Wrong token or missing headers must return 401
        unauth = client.post("/api/v1/deepspace/pairing/proxy/fs/read", json={"path": "."})
        assert unauth.status_code == 401
        bad = client.post(
            "/api/v1/deepspace/pairing/proxy/fs/read",
            json={"path": "."},
            headers={"X-DeepSpace-Machine-Id": machine_id, "Authorization": "Bearer wrong"},
        )
        assert bad.status_code == 401

        headers = {"X-DeepSpace-Machine-Id": machine_id, "Authorization": f"Bearer {token}"}

        # 4. Write, read, and delete real file inside ws_dir via proxy endpoints
        write_resp = client.post(
            "/api/v1/deepspace/pairing/proxy/fs/write",
            json={"path": "notes.txt", "content": "hello from paired machine"},
            headers=headers,
        )
        assert write_resp.status_code == 200
        assert (ws_dir / "notes.txt").read_text(encoding="utf-8") == "hello from paired machine"

        read_resp = client.post(
            "/api/v1/deepspace/pairing/proxy/fs/read",
            json={"path": "notes.txt"},
            headers=headers,
        )
        assert read_resp.status_code == 200
        assert "hello from paired machine" in read_resp.json()["content"]

        # 5. Path traversal outside ws_dir must be refused
        escape_resp = client.post(
            "/api/v1/deepspace/pairing/proxy/fs/read",
            json={"path": "../../etc/passwd"},
            headers=headers,
        )
        assert escape_resp.status_code == 200
        assert escape_resp.json()["status"] == "error"

        # 6. Delete file via proxy
        del_resp = client.post(
            "/api/v1/deepspace/pairing/proxy/fs/delete",
            json={"path": "notes.txt"},
            headers=headers,
        )
        assert del_resp.status_code == 200
        assert not (ws_dir / "notes.txt").exists()
