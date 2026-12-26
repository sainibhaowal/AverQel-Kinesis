"""End-to-end unit tests for the four OpenCode-inspired DeepSpace features:
1. Post-edit Auto-Formatter (`formatter.py` + `tools/fs.py`)
2. MCP Live Events (`mcp_events.py` + `mcp_runtime.py` + `list_mcp_events` tool)
3. Git Worktree Isolation (`worktree.py` + `tools/worktree.py`)
4. Voice Input / Dictation (`voice.py`)
"""

from __future__ import annotations

import hashlib
import subprocess
import uuid
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

from app.core.config import Settings
from app.deepspace.services.integrations.media.voice import (
    VoiceError,
    get_voice_status,
    transcribe_audio,
)
from app.deepspace.services.mcp import mcp_events
from app.deepspace.services.tools import NATIVE_TOOL_SPECS
from app.deepspace.services.tools._base import ToolContext
from app.deepspace.services.tools.discovery.mcp_resource import _list_mcp_events
from app.deepspace.services.tools.fs.operations import _fs_str_replace, _fs_write
from app.deepspace.services.tools.fs.worktree import (
    _worktree_create,
    _worktree_list,
    _worktree_remove,
)
from app.deepspace.services.workspace.code.formatter import format_file_if_enabled
from app.deepspace.services.workspace.core.worktree import (
    WorktreeError,
    create_worktree,
    list_worktrees,
    remove_worktree,
    worktree_diff,
)

pytestmark = pytest.mark.unit_no_db


def _make_context(workspace_root, *, tenant_id: str = "t-1", user_id: str = "u-1"):
    settings = Settings(deepspace_auto_format_enabled=True)
    auth = SimpleNamespace(tenant_id=tenant_id, user_id=user_id)
    return ToolContext(
        auth=auth,
        db=None,
        settings=settings,
        conversation_id=str(uuid.uuid4()),
        task_store=None,
        tool_result_store=None,
        provider_registry=None,
        workspace_root=workspace_root,
    )


# ---------------------------------------------------------------------------
# 1. Auto-Formatter After File Edits
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_auto_formatter_runs_on_fs_write_and_updates_version(tmp_path):
    ctx = _make_context(tmp_path)
    ugly_python = "def   hello(  x,y  ):\n    return   x+y\n"

    result = await _fs_write(
        {"path": "sample.py", "content": ugly_python, "mode": "overwrite"},
        ctx,
    )
    assert result["status"] == "ok"
    written_file = tmp_path / "sample.py"
    assert written_file.is_file()
    final_bytes = written_file.read_bytes()
    assert result["version"] == hashlib.sha256(final_bytes).hexdigest()

    # If ruff or black is installed in the environment, formatting cleaned it up
    if result.get("formatted"):
        assert result["formatter"] in {"ruff", "black"}
        assert "def hello(x, y):" in written_file.read_text(encoding="utf-8")


@pytest.mark.asyncio
async def test_auto_formatter_runs_on_fs_str_replace_and_never_fails_when_disabled(tmp_path):
    ctx = _make_context(tmp_path)
    init_res = await _fs_write({"path": "app.py", "content": "x = 1\n", "mode": "overwrite"}, ctx)
    assert init_res["status"] == "ok"
    target = tmp_path / "app.py"

    res = await _fs_str_replace(
        {"path": "app.py", "old_string": "x = 1", "new_string": "x=2"},
        ctx,
    )
    assert res["status"] == "ok"
    assert "x" in target.read_text(encoding="utf-8")

    outcome = await format_file_if_enabled(target, workspace_root=tmp_path, enabled=False)
    assert outcome.formatted is False
    assert outcome.changed is False


# ---------------------------------------------------------------------------
# 2. MCP Live Events
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_mcp_live_events_record_filter_and_tool(tmp_path):
    mcp_events.clear_mcp_events(tenant_id="tenant-a", user_id="user-a")
    mcp_events.record_mcp_event(
        server="github-mcp",
        event="notifications/resources/updated",
        data={"uri": "repo://org/app/README.md"},
        tenant_id="tenant-a",
        user_id="user-a",
    )
    mcp_events.record_mcp_event(
        server="slack-mcp",
        event="notifications/message",
        data={"channel": "#eng"},
        tenant_id="tenant-a",
        user_id="user-a",
    )

    all_events = mcp_events.list_mcp_events(tenant_id="tenant-a", user_id="user-a")
    assert len(all_events) == 2

    ctx = _make_context(tmp_path, tenant_id="tenant-a", user_id="user-a")
    tool_res = await _list_mcp_events({"server": "github-mcp", "limit": 10}, ctx)
    assert tool_res["status"] == "ok"
    assert tool_res["count"] == 1
    assert tool_res["events"][0]["server"] == "github-mcp"
    assert tool_res["events"][0]["event"] == "notifications/resources/updated"

    cleared = mcp_events.clear_mcp_events(tenant_id="tenant-a", user_id="user-a")
    assert cleared == 2
    assert mcp_events.list_mcp_events(tenant_id="tenant-a", user_id="user-a") == []


# ---------------------------------------------------------------------------
# 3. Git Worktree Isolation
# ---------------------------------------------------------------------------


def _init_git_repo(repo_dir):
    subprocess.run(["git", "init"], cwd=str(repo_dir), check=True, capture_output=True)
    subprocess.run(
        ["git", "config", "user.email", "test@averqel.local"],
        cwd=str(repo_dir),
        check=True,
        capture_output=True,
    )
    subprocess.run(
        ["git", "config", "user.name", "AverQel Test"],
        cwd=str(repo_dir),
        check=True,
        capture_output=True,
    )
    (repo_dir / "README.md").write_text("# Test Repo\n", encoding="utf-8")
    subprocess.run(["git", "add", "README.md"], cwd=str(repo_dir), check=True, capture_output=True)
    subprocess.run(
        ["git", "commit", "-m", "initial"],
        cwd=str(repo_dir),
        check=True,
        capture_output=True,
    )


@pytest.mark.asyncio
async def test_git_worktree_lifecycle_and_tools(monkeypatch, tmp_path):
    repo_dir = tmp_path / "repo"
    repo_dir.mkdir()
    _init_git_repo(repo_dir)
    averqel_home = tmp_path / "averqel_home"
    monkeypatch.setenv("AVERQEL_HOME", str(averqel_home))
    settings = Settings()

    info = create_worktree(repo_dir, name="feature-alpha", settings=settings)
    assert info.branch == "deepspace/feature-alpha"
    assert (tmp_path / "averqel_home" / "worktrees").exists()

    listed = list_worktrees(repo_dir, settings=settings)
    assert any(
        item["branch"] == "deepspace/feature-alpha" and item["is_managed"] for item in listed
    )

    diff_res = worktree_diff(repo_dir / info.directory)
    assert diff_res["status"] == ""

    # Refuses removing unmanaged main repo
    with pytest.raises(WorktreeError) as exc_info:
        remove_worktree(repo_dir, directory=str(repo_dir), settings=settings)
    assert exc_info.value.code == "WORKTREE_NOT_MANAGED"

    removed = remove_worktree(repo_dir, directory=info.directory, settings=settings)
    assert removed["removed"] is True
    assert removed["branch_deleted"] is True

    # Verify native tools work end-to-end as well
    ctx = _make_context(repo_dir)
    created = await _worktree_create({"name": "tool-branch"}, ctx)
    assert created["status"] == "ok"
    wt_dir = created["worktree"]["directory"]

    listed_tool = await _worktree_list({}, ctx)
    assert listed_tool["status"] == "ok"
    assert any(w["directory"] == wt_dir for w in listed_tool["worktrees"])

    removed_tool = await _worktree_remove({"directory": wt_dir, "force": True}, ctx)
    assert removed_tool["status"] == "ok"
    assert removed_tool["removed"] is True


# ---------------------------------------------------------------------------
# 4. Voice Input / Dictation
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_voice_status_and_transcription(monkeypatch, tmp_path):
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    monkeypatch.delenv("GEMINI_STT_MODEL", raising=False)
    monkeypatch.setattr(
        "app.deepspace.services.integrations.media.voice.shutil.which", lambda _name: None
    )
    monkeypatch.setattr(
        "app.deepspace.services.integrations.media.voice_sherpa.is_sherpa_available", lambda: False
    )

    settings_none = Settings()
    status_none = get_voice_status(settings_none)
    assert status_none == {
        "available": False,
        "provider": None,
        "model": None,
        "streaming": False,
        "model_ready": False,
    }

    with pytest.raises(VoiceError) as exc_empty:
        await transcribe_audio(b"", settings=settings_none)
    assert exc_empty.value.code == "VOICE_EMPTY_AUDIO"

    with pytest.raises(VoiceError) as exc_unavail:
        await transcribe_audio(b"RIFF....", settings=settings_none)
    assert exc_unavail.value.code == "VOICE_PROVIDER_UNAVAILABLE"
    assert exc_unavail.value.status_code == 503

    monkeypatch.setenv("OPENAI_API_KEY", "sk-test-key")
    settings_openai = Settings()
    status_openai = get_voice_status(settings_openai)
    assert status_openai["available"] is True
    assert status_openai["provider"] == "openai"

    mock_response = MagicMock()
    mock_response.status_code = 200
    mock_response.json.return_value = {"text": "Deploy the DeepSpace update"}
    mock_client = AsyncMock()
    mock_client.__aenter__.return_value = mock_client
    mock_client.__aexit__.return_value = None
    mock_client.post.return_value = mock_response

    with patch(
        "app.deepspace.services.integrations.media.voice.httpx.AsyncClient",
        return_value=mock_client,
    ):
        result = await transcribe_audio(b"fake-webm-bytes", settings=settings_openai)
    assert result["text"] == "Deploy the DeepSpace update"
    assert result["provider"] == "openai"


def test_new_native_tools_registered():
    names = {spec.name for spec in NATIVE_TOOL_SPECS}
    assert {"list_mcp_events", "worktree_create", "worktree_list", "worktree_remove"} <= names


def test_sherpa_streaming_session_emits_partial_and_final(monkeypatch):
    from app.deepspace.services.integrations.media import voice_sherpa

    monkeypatch.setattr(voice_sherpa, "is_sherpa_available", lambda: True)
    monkeypatch.setattr(voice_sherpa, "is_sherpa_model_ready", lambda _s=None: True)
    status = get_voice_status(Settings())
    assert status["available"] is True
    assert status["provider"] == "sherpa-onnx"
    assert status["streaming"] is True

    fake_stream = MagicMock()
    fake_recognizer = MagicMock()
    fake_recognizer.create_stream.return_value = fake_stream
    fake_recognizer.is_ready.side_effect = [True, False, True, False, False]
    fake_recognizer.get_result.side_effect = ["hello", "hello world", "hello world"]
    fake_recognizer.is_endpoint.side_effect = [False, True]

    session = voice_sherpa.SherpaStreamingSession(fake_recognizer, sample_rate=16_000)
    ev1 = session.accept_pcm_bytes(b"\x00\x00\x80\x3f" * 4, sample_format="f32le")
    assert ev1 == [{"type": "partial", "text": "hello"}]

    ev2 = session.accept_pcm_bytes(b"\x00\x00\x80\x3f" * 4, sample_format="f32le")
    assert ev2 == [{"type": "final", "text": "hello world"}]

    fin = session.finish()
    assert fin == {"type": "final", "text": "hello world"}
