from __future__ import annotations

import subprocess
import uuid
from pathlib import Path
from types import SimpleNamespace

import pytest

from app.core.config import Settings
from app.deepspace.api.workspace import worktrees as worktree_api
from app.deepspace.services.workspace.core import worktree

pytestmark = pytest.mark.unit_no_db


def test_root_discovery_allows_git_to_cross_filesystem_boundaries(monkeypatch, tmp_path):
    repo = tmp_path / "mounted-workspace"
    repo.mkdir()
    subprocess.run(["git", "init", str(repo)], check=True, capture_output=True)
    original_run = subprocess.run
    observed: dict[str, object] = {}

    def capture_git_environment(command, **kwargs):
        if command[:3] == ["git", "rev-parse", "--show-toplevel"]:
            observed["env"] = kwargs.get("env")
        return original_run(command, **kwargs)

    monkeypatch.setattr(worktree.subprocess, "run", capture_git_environment)

    assert worktree.resolve_git_root(repo) == repo.resolve()
    assert observed["env"]["GIT_DISCOVERY_ACROSS_FILESYSTEM"] == "1"


def test_other_git_commands_do_not_change_inherited_discovery_environment(monkeypatch):
    observed: dict[str, object] = {}

    class Completed:
        returncode = 0
        stdout = "ok"
        stderr = ""

    def capture_git_environment(_command, **kwargs):
        observed["env"] = kwargs.get("env")
        return Completed()

    monkeypatch.setattr(worktree.subprocess, "run", capture_git_environment)

    assert worktree._run_git(Path("."), ["status", "--short"]) == "ok"
    assert observed["env"] is None


def test_non_git_workspace_returns_actionable_worktree_error(tmp_path):
    with pytest.raises(worktree.WorktreeError) as caught:
        worktree.resolve_git_root(tmp_path)

    assert caught.value.code == "WORKSPACE_NOT_GIT_REPOSITORY"
    assert "Choose a Git-backed workspace" in caught.value.message
    assert "initialize Git" in caught.value.message


def test_worktree_status_reports_non_git_workspace_without_failing(monkeypatch, tmp_path):
    monkeypatch.setattr(worktree_api, "_resolve_workspace_root", lambda *_args: tmp_path)
    auth = SimpleNamespace(tenant_id=uuid.uuid4(), user_id=uuid.uuid4())

    result = worktree_api.get_worktrees(
        auth=auth,
        _perm=None,
        db=None,
        settings=Settings(),
        workspace_id="plain-folder",
    )

    assert result["is_git_repo"] is False
    assert result["worktrees"] == []
    assert "Choose a Git-backed workspace" in result["message"]
