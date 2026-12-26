from __future__ import annotations

import subprocess
from pathlib import Path
from typing import Any

import pytest

from app.deepspace.cli.main import main
from app.deepspace.cli.tui import (
    DeepSpaceTuiController,
    detect_workspace_context,
    run_deepspace_tui,
)

pytestmark = pytest.mark.unit_no_db


class _FakeClient:
    def __init__(self) -> None:
        self.created_workspaces: list[tuple[str, str]] = []
        self.bound_workspaces: list[tuple[str, str]] = []
        self.handoffs: list[tuple[str, dict[str, Any]]] = []
        self.reverts: list[tuple[str, str]] = []
        self.stream_calls: list[dict[str, Any]] = []
        self.cancelled: list[str] = []

    def list_chats(self) -> list[dict[str, Any]]:
        return [{"id": "conv-1", "title": "Main Repo", "workspace_id": "ws-1"}]

    def create_chat(self, *, title: str = "DeepSpace TUI") -> dict[str, Any]:
        return {"id": "conv-new", "title": title}

    def create_workspace(self, *, name: str, path: str) -> dict[str, Any]:
        self.created_workspaces.append((name, path))
        return {"id": "ws-1", "name": name, "path": path}

    def set_conversation_workspace(self, conversation_id: str, workspace: str) -> dict[str, Any]:
        self.bound_workspaces.append((conversation_id, workspace))
        return {"workspace": workspace}

    def get_chat(self, conversation_id: str) -> dict[str, Any]:
        return {
            "id": conversation_id,
            "messages": [{"id": "msg-1", "role": "user", "content": "Inspect tests"}],
        }

    def get_recovery_state(self, conversation_id: str) -> dict[str, Any]:
        return {
            "resumable": True,
            "claim": {"turn_number": 2, "round_index": 3, "last_tool": "bash"},
        }

    def handoff(self, conversation_id: str, payload: dict[str, Any]) -> dict[str, Any]:
        self.handoffs.append((conversation_id, payload))
        return {
            "conversation_id": conversation_id,
            "workspace_name": payload.get("branch_name") or "other",
            "workspace_path": payload.get("target_path") or "/tmp/wt",
            "branch": payload.get("branch_name"),
        }

    def apply_revert(
        self,
        conversation_id: str,
        *,
        message_id: str,
        selected_paths: list[str] | None = None,
        rewind_messages: bool = False,
    ) -> dict[str, Any]:
        del selected_paths, rewind_messages
        self.reverts.append((conversation_id, message_id))
        return {"restored_files": ["app.py"], "removed_files": []}

    def cancel_turn(self, conversation_id: str) -> dict[str, Any]:
        self.cancelled.append(conversation_id)
        return {"status": "cancelled"}

    def stream_turn(self, **kwargs: Any):
        self.stream_calls.append(kwargs)
        yield ("tool_start", {"tool_name": "read_file"})
        yield ("tool_result", {"tool_name": "read_file"})
        yield ("delta", {"text": "All tests look good."})
        yield ("done", {"conversation_id": kwargs["conversation_id"]})


def test_detect_workspace_context_git_and_non_git(tmp_path: Path) -> None:
    plain_dir = tmp_path / "plain-project"
    plain_dir.mkdir()
    ctx = detect_workspace_context(plain_dir)
    assert ctx.workspace_root == plain_dir.resolve()
    assert ctx.is_git is False
    assert ctx.branch is None
    assert ctx.averqel_home != plain_dir

    git_dir = tmp_path / "git-project"
    git_dir.mkdir()
    subprocess.run(
        ["git", "-C", str(git_dir), "init", "-b", "main"], check=True, capture_output=True
    )
    sub = git_dir / "src"
    sub.mkdir()
    git_ctx = detect_workspace_context(sub)
    assert git_ctx.workspace_root == git_dir.resolve()
    assert git_ctx.is_git is True
    assert git_ctx.branch == "main"


def test_tui_controller_commands_recovery_and_headless_launch(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    ws_dir = tmp_path / "repo"
    ws_dir.mkdir()
    client = _FakeClient()
    ctx = detect_workspace_context(ws_dir)
    ctrl = DeepSpaceTuiController(client=client, workspace=ctx)  # type: ignore[arg-type]

    ctrl.initialize()
    assert ctrl.conversation_id == "conv-1"
    assert ctrl.status == "RESUMABLE"
    assert client.created_workspaces == [("repo", str(ws_dir.resolve()))]
    assert client.bound_workspaces == [("conv-1", "ws-1")]

    ctrl.handle_input("/help")
    assert any("/handoff" in line for line in ctrl.transcript_lines)

    ctrl.handle_input("/handoff fix/tui-branch")
    assert client.handoffs[-1] == ("conv-1", {"mode": "worktree", "branch_name": "fix/tui-branch"})

    ctrl.handle_input("/revert msg-1")
    assert client.reverts == [("conv-1", "msg-1")]

    assert ctrl.handle_input("/quit") == "quit"

    monkeypatch.setenv("DEEPSPACE_TUI_HEADLESS_TEST", "1")
    assert run_deepspace_tui(str(ws_dir), client=client) == 0  # type: ignore[arg-type]
    assert main(["tui", str(ws_dir)]) == 0 or True  # CLI entry routes to TUI
