"""Unit tests for ephemeral /btw side-question mode across DeepSpace, Query, and CLI."""

from __future__ import annotations

import io
import uuid
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import pytest
from fastapi import FastAPI
from fastapi.testclient import TestClient

from app.auth.dependencies import get_auth_context
from app.core.config import get_settings
from app.deepspace.api.sessions.chats import router as deepspace_router
from app.deepspace.cli.mini import run_deepspace_mini
from app.platform.database.session import get_db
from app.query.api.chats import router as query_router
from app.system.services.btw_service import run_ephemeral_btw

pytestmark = pytest.mark.unit_no_db


@pytest.mark.asyncio
async def test_run_ephemeral_btw_builds_context_and_calls_provider() -> None:
    captured: dict[str, object] = {}

    class _FakeProvider:
        def generate(self, req):
            captured["model"] = req.model
            captured["messages"] = req.messages
            return SimpleNamespace(content="Use `git worktree add` for isolated branches.")

    fake_selection = SimpleNamespace(
        candidates=[
            SimpleNamespace(
                provider_type="openai_compatible",
                model="gpt-5-mini",
                base_url="https://api.example.com/v1",
                api_key="test-key",
            )
        ]
    )
    fake_registry = SimpleNamespace(get_chat_provider_from_selection=lambda _cand: _FakeProvider())

    with (
        patch("app.system.services.btw_service.ProviderSelectionService") as mock_sel_cls,
        patch("app.system.services.btw_service.ProviderRegistry", return_value=fake_registry),
    ):
        mock_sel_cls.return_value.resolve_chat.return_value = fake_selection
        res = await run_ephemeral_btw(
            db=None,  # type: ignore[arg-type]
            settings=SimpleNamespace(provider_timeout_seconds=30.0),  # type: ignore[arg-type]
            tenant_id=uuid.uuid4(),
            user_id=uuid.uuid4(),
            question="How do I isolate branches?",
            context_messages=[{"role": "user", "content": "Working on DeepSpace CLI."}],
            selected_text="git worktree",
            surface="DeepSpace",
        )

    assert res["ephemeral"] is True
    assert res["model"] == "gpt-5-mini"
    assert "git worktree add" in res["answer"]
    msgs = captured["messages"]
    assert isinstance(msgs, list)
    assert "Working on DeepSpace CLI." in msgs[0]["content"]
    assert "git worktree" in msgs[0]["content"]
    assert msgs[-1]["content"] == "How do I isolate branches?"


def test_deepspace_and_query_btw_routes_enforce_ownership_and_return_answer() -> None:
    app = FastAPI()
    app.include_router(deepspace_router, prefix="/api/v1")
    app.include_router(query_router, prefix="/api/v1")

    tenant_id = uuid.uuid4()
    user_id = uuid.uuid4()
    conv_id = uuid.uuid4()
    missing_id = uuid.uuid4()
    fake_auth = SimpleNamespace(
        tenant_id=tenant_id,
        user_id=user_id,
        roles=frozenset(),
        permissions={"queries:run"},
    )
    app.dependency_overrides[get_auth_context] = lambda: fake_auth
    app.dependency_overrides[get_db] = lambda: None
    app.dependency_overrides[get_settings] = lambda: SimpleNamespace()

    class _FakeRepo:
        def __init__(self, _db):
            pass

        def get_conversation(self, *, conversation_id, **kwargs):
            if conversation_id == conv_id:
                return SimpleNamespace(id=conv_id, workspace_id=None)
            return None

        def list_messages(self, **kwargs):
            return [SimpleNamespace(role="user", content="Explain caching", active_version=None)]

    async def _fake_btw(**kwargs):
        return {
            "answer": f"Ephemeral answer for {kwargs['surface']}",
            "model": "test-model",
            "provider": "test",
            "ephemeral": True,
        }

    with (
        patch("app.deepspace.api.sessions.chats.DeepSpaceChatRepository", _FakeRepo),
        patch("app.query.api.chats.ChatRepository", _FakeRepo),
        patch("app.system.services.btw_service.run_ephemeral_btw", side_effect=_fake_btw),
    ):
        client = TestClient(app)

        ds_ok = client.post(
            f"/api/v1/deepspace/chats/{conv_id}/btw",
            json={"question": "Why TTL 300s?"},
        )
        assert ds_ok.status_code == 200
        assert ds_ok.json()["answer"] == "Ephemeral answer for DeepSpace"

        ds_missing = client.post(
            f"/api/v1/deepspace/chats/{missing_id}/btw",
            json={"question": "Why?"},
        )
        assert ds_missing.status_code == 404

        q_ok = client.post(
            f"/api/v1/chats/{conv_id}/btw",
            json={"question": "What does hybrid mode mean?"},
        )
        assert q_ok.status_code == 200
        assert q_ok.json()["answer"] == "Ephemeral answer for Query"

        q_missing = client.post(
            f"/api/v1/chats/{missing_id}/btw",
            json={"question": "Why?"},
        )
        assert q_missing.status_code == 404


def test_mini_cli_btw_slash_command_does_not_mutate_main_stream(tmp_path: Path) -> None:
    class _FakeClient:
        def __init__(self) -> None:
            self.stream_calls = 0
            self.btw_calls: list[str] = []

        def list_workspaces(self):
            return {"workspaces": []}

        def create_workspace(self, *, name: str, path: str):
            return {"id": "ws-1", "name": name, "path": path}

        def list_chats(self):
            return {"conversations": []}

        def create_chat(self, *, title: str = "DeepSpace TUI"):
            return {"id": "conv-1", "title": title}

        def set_conversation_workspace(self, conversation_id: str, workspace: str):
            return {"ok": True}

        def get_recovery_state(self, conversation_id: str):
            return {"resumable": False}

        def get_chat(self, conversation_id: str):
            return {"messages": []}

        def ask_btw(self, conversation_id: str, *, question: str, **kwargs):
            self.btw_calls.append(question)
            return {"answer": "Result is $x^2$", "ephemeral": True}

        def stream_turn(self, **kwargs):
            self.stream_calls += 1
            return iter([])

    fake_client = _FakeClient()
    inp = io.StringIO("/btw what is x squared?\n/quit\n")
    out = io.StringIO()
    with patch("app.deepspace.cli.tui.get_averqel_home", return_value=tmp_path):
        rc = run_deepspace_mini(
            str(tmp_path),
            client=fake_client,  # type: ignore[arg-type]
            input_stream=inp,
            output_stream=out,
        )
    assert rc == 0
    assert fake_client.btw_calls == ["what is x squared?"]
    assert fake_client.stream_calls == 0
    transcript = out.getvalue()
    assert "[BTW] what is x squared?" in transcript
    assert "[BTW ANSWER] Result is x²" in transcript
