from __future__ import annotations

import uuid
from datetime import UTC, datetime
from pathlib import Path
from types import SimpleNamespace

import pytest

from app.auth.dependencies import AuthContext
from app.core.config import get_settings
from app.deepspace.services.plugins.presets import all_tool_names, read_only_tool_names
from app.deepspace.services.tools import NATIVE_TOOL_SPECS, SETTINGS_GATED_TOOLS
from app.deepspace.services.tools._base import ToolContext
from app.deepspace.services.tools.runtime.terminal import _user_terminal_list, _user_terminal_read

pytestmark = pytest.mark.unit_no_db


def _make_context(
    *, tenant_id: uuid.UUID, user_id: uuid.UUID, conversation_id: uuid.UUID
) -> ToolContext:
    return ToolContext(
        auth=AuthContext(
            tenant_id=tenant_id,
            user_id=user_id,
            roles=frozenset(["user"]),
            token_id="test-token",
        ),
        settings=get_settings(),
        conversation_id=conversation_id,
        workspace_root=Path("/tmp"),
        parent_agent_id=uuid.uuid4(),
        db=None,  # type: ignore[arg-type]
        task_store=None,  # type: ignore[arg-type]
        tool_result_store=None,  # type: ignore[arg-type]
        provider_registry=None,  # type: ignore[arg-type]
    )


def test_user_terminal_tools_are_registered_gated_and_in_presets() -> None:
    names = {tool.name for tool in NATIVE_TOOL_SPECS}
    assert "user_terminal_list" in names
    assert "user_terminal_read" in names
    assert SETTINGS_GATED_TOOLS["user_terminal_list"] == "deepspace_terminal_enabled"
    assert SETTINGS_GATED_TOOLS["user_terminal_read"] == "deepspace_terminal_enabled"
    assert "user_terminal_list" in read_only_tool_names()
    assert "user_terminal_read" in read_only_tool_names()
    assert "user_terminal_list" in all_tool_names()
    assert "user_terminal_read" in all_tool_names()


@pytest.mark.asyncio
async def test_user_terminal_list_and_read_scope_and_non_destructive_peek(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    tenant_id = uuid.uuid4()
    user_id = uuid.uuid4()
    conversation_id = uuid.uuid4()
    ctx = _make_context(tenant_id=tenant_id, user_id=user_id, conversation_id=conversation_id)

    class _FakeBuffer:
        def __init__(self, text: str) -> None:
            self.text = text

        def peek(self, _max_bytes: int) -> str:
            return self.text

    user_session = SimpleNamespace(
        id="user-term-1",
        shell="bash",
        cwd=Path("/workspace/project"),
        agent_id=None,
        activity_state="idle",
        created_at=datetime.now(UTC),
        process=SimpleNamespace(buffer=_FakeBuffer("line 1\nline 2\nError: build failed\n")),
    )
    agent_session = SimpleNamespace(
        id="agent-term-1",
        shell="bash",
        cwd=Path("/workspace/project"),
        agent_id=ctx.parent_agent_id,
        activity_state="busy",
        created_at=datetime.now(UTC),
        process=SimpleNamespace(buffer=_FakeBuffer("agent secret")),
    )

    class _FakeManager:
        async def sweep(self) -> None:
            return None

        def list(self, **_kwargs: object) -> list[SimpleNamespace]:
            return [user_session, agent_session]

    monkeypatch.setattr(
        "app.deepspace.services.tools.runtime.terminal.terminal_manager", lambda: _FakeManager()
    )
    monkeypatch.setattr(
        "app.deepspace.services.remote.pty_daemon.read_pty_log", lambda *_args, **_kw: ""
    )

    listed = await _user_terminal_list({}, ctx)
    assert listed["status"] == "ok"
    assert len(listed["terminals"]) == 1
    assert listed["terminals"][0]["id"] == "user-term-1"
    assert listed["terminals"][0]["running"] == "no"

    read_res = await _user_terminal_read({"id": "user-term-1", "lines": 2}, ctx)
    assert read_res["status"] == "ok"
    assert read_res["lines"] == 2
    assert read_res["content"] == "line 2\nError: build failed"

    # Agent-owned session must be rejected by user_terminal_read
    denied = await _user_terminal_read({"id": "agent-term-1", "lines": 10}, ctx)
    assert denied["status"] == "error"
