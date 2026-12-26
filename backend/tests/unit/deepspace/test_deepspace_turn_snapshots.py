from __future__ import annotations

import uuid
from pathlib import Path

import pytest

from app.deepspace.services.context.conversation.turn_snapshots import TurnSnapshotService

pytestmark = pytest.mark.unit_no_db


def test_turn_snapshot_capture_preview_selective_revert_and_undo(tmp_path: Path) -> None:
    workspace = tmp_path / "workspace"
    workspace.mkdir()
    store_dir = tmp_path / "snapshots"

    file_a = workspace / "app.py"
    file_b = workspace / "keep.py"
    file_a.write_text("v1\n", encoding="utf-8")
    file_b.write_text("keep_v1\n", encoding="utf-8")

    tenant_id = uuid.uuid4()
    conv_id = uuid.uuid4()
    msg_1 = uuid.uuid4()

    svc = TurnSnapshotService(base_dir=store_dir)
    captured = svc.capture_message_snapshot(
        tenant_id=tenant_id,
        conversation_id=conv_id,
        message_id=msg_1,
        workspace_root=workspace,
        role="assistant",
        turn=1,
    )
    assert captured["file_count"] == 2

    # Simulate subsequent turns modifying file_a, modifying file_b, and adding file_c
    file_a.write_text("v2_broken\n", encoding="utf-8")
    file_b.write_text("keep_v2_wanted\n", encoding="utf-8")
    file_c = workspace / "extra.py"
    file_c.write_text("new_file\n", encoding="utf-8")

    preview = svc.preview_revert(
        tenant_id=tenant_id,
        conversation_id=conv_id,
        message_id=msg_1,
        workspace_root=workspace,
    )
    paths = {item["path"]: item["status"] for item in preview["files"]}
    assert paths == {
        "app.py": "modified",
        "keep.py": "modified",
        "extra.py": "added",
    }

    # Selectively revert ONLY app.py and extra.py, keeping keep.py at keep_v2_wanted
    applied = svc.apply_revert(
        tenant_id=tenant_id,
        conversation_id=conv_id,
        message_id=msg_1,
        workspace_root=workspace,
        selected_paths=["app.py", "extra.py"],
    )
    assert applied["has_undo_revert"] is True
    assert file_a.read_text(encoding="utf-8") == "v1\n"
    assert file_b.read_text(encoding="utf-8") == "keep_v2_wanted\n"
    assert not file_c.exists()

    # Undo the revert -> restores app.py to v2_broken and recreates extra.py
    undone = svc.undo_revert(
        tenant_id=tenant_id,
        conversation_id=conv_id,
        workspace_root=workspace,
    )
    assert undone["has_undo_revert"] is False
    assert file_a.read_text(encoding="utf-8") == "v2_broken\n"
    assert file_b.read_text(encoding="utf-8") == "keep_v2_wanted\n"
    assert file_c.read_text(encoding="utf-8") == "new_file\n"
