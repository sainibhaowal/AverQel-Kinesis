from __future__ import annotations

import pytest

from app.deepspace.api.sessions.chats import ConversationHandoffRequest

pytestmark = pytest.mark.unit_no_db


def test_conversation_handoff_request_supports_worktree_workspace_and_directory() -> None:
    wt = ConversationHandoffRequest(
        mode="worktree",
        branch_name="fix/auth-bug",
        base_ref="main",
        summary="Isolated auth bug fix",
        create_new_session=False,
    )
    assert wt.mode == "worktree"
    assert wt.branch_name == "fix/auth-bug"
    assert wt.base_ref == "main"

    ws = ConversationHandoffRequest(
        mode="workspace",
        target_workspace_id="ws-123",
        create_new_session=True,
    )
    assert ws.mode == "workspace"
    assert ws.target_workspace_id == "ws-123"
    assert ws.create_new_session is True

    directory = ConversationHandoffRequest(
        mode="directory",
        target_path="/tmp/other-project",
        target_name="Other Project",
    )
    assert directory.mode == "directory"
    assert directory.target_path == "/tmp/other-project"
