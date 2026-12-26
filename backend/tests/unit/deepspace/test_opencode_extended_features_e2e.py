"""End-to-end unit tests for the second batch of OpenCode-inspired DeepSpace features:
1. Image & Video Generation (`media_gen.py` + `tools/media_gen.py`)
2. Multi-File `apply_patch` Tool (`tools/patch.py` + `codex_patch.py`)
3. Persistent Daemonized PTYs (`pty_daemon.py` + `terminals.py`)
4. Official Figma Built-in Plugin (`plugins/builtin/figma/`)
"""

from __future__ import annotations

import base64
import uuid
from types import SimpleNamespace
from typing import Any
from unittest.mock import AsyncMock, MagicMock, patch

import pytest

import app.deepspace.services.integrations.media.media_gen as media_gen
import app.deepspace.services.tools.fs.patch as patch_tool
from app.core.config import Settings
from app.deepspace.plugins.builtin.figma.handler import FIGMA_MCP_URL, figma_connect_guide
from app.deepspace.services.integrations.media.media_gen import (
    MediaGenError,
    generate_image,
    generate_video,
    get_media_generation_status,
)
from app.deepspace.services.plugins.core import plugin_registry
from app.deepspace.services.remote import pty_daemon
from app.deepspace.services.tools import NATIVE_TOOL_SPECS
from app.deepspace.services.tools._base import ToolContext
from app.deepspace.services.tools.fs.patch import _apply_patch
from app.deepspace.services.tools.media.media_gen import _generate_image, _generate_video
from app.deepspace.services.workspace.files.filesystem import get_filesystem_service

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


def _mark_patch_sources_observed(context: ToolContext, *paths: str) -> None:
    fs = get_filesystem_service(context)
    for path in paths:
        resolved = fs._resolve(path)
        fs._observation_policy.record_read(
            tenant_id=str(context.auth.tenant_id),
            conversation_id=str(context.conversation_id),
            path=resolved.relative,
            version=fs._version(resolved.absolute),
            present=True,
        )


# ---------------------------------------------------------------------------
# 1. Image & Video Generation
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_image_and_video_generation_e2e(monkeypatch, tmp_path):
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    monkeypatch.setattr(media_gen.asyncio, "sleep", AsyncMock())
    status_off = get_media_generation_status(Settings())
    assert status_off["image_available"] is False
    assert status_off["video_available"] is False

    with pytest.raises(MediaGenError) as exc_img:
        await generate_image("A mountain", workspace_root=tmp_path, settings=Settings())
    assert exc_img.value.code == "MEDIA_PROVIDER_UNAVAILABLE"

    with pytest.raises(MediaGenError) as exc_vid:
        await generate_video("A river", workspace_root=tmp_path, settings=Settings())
    assert exc_vid.value.code == "MEDIA_PROVIDER_UNAVAILABLE"

    monkeypatch.setenv("OPENAI_API_KEY", "sk-test-media")
    status_on = get_media_generation_status(Settings())
    assert status_on["image_available"] is True
    assert status_on["video_available"] is True

    fake_png = b"\x89PNG\r\n\x1a\nfake-png"
    fake_mp4 = b"\x00\x00\x00\x18ftypmp42fake-mp4"

    mock_img_resp = MagicMock()
    mock_img_resp.status_code = 200
    mock_img_resp.is_error = False
    mock_img_resp.json.return_value = {
        "data": [{"b64_json": base64.b64encode(fake_png).decode("ascii")}]
    }

    mock_vid_resp = MagicMock()
    mock_vid_resp.status_code = 200
    mock_vid_resp.is_error = False
    mock_vid_resp.json.return_value = {"id": "video-job-1", "status": "queued"}
    video_status = MagicMock()
    video_status.is_error = False
    video_status.json.return_value = {"id": "video-job-1", "status": "completed"}
    video_content = MagicMock()
    video_content.is_error = False
    video_content.content = fake_mp4
    cleanup_response = MagicMock()
    cleanup_response.is_error = False
    cleanup_response.status_code = 204

    mock_client = AsyncMock()
    mock_client.__aenter__.return_value = mock_client
    mock_client.__aexit__.return_value = None
    mock_client.post.side_effect = [mock_img_resp, mock_vid_resp]
    mock_client.get.side_effect = [video_status, video_content]
    mock_client.delete.return_value = cleanup_response

    ctx = _make_context(tmp_path)
    with patch(
        "app.deepspace.services.integrations.media.media_gen.httpx.AsyncClient",
        return_value=mock_client,
    ):
        img_res = await _generate_image({"prompt": "Neon skyline", "path": "out/skyline.png"}, ctx)
        vid_res = await _generate_video(
            {"prompt": "Drone flyover", "duration": 4, "aspect": "16:9", "path": "out/fly.mp4"},
            ctx,
        )

    assert img_res["status"] == "ok"
    assert (tmp_path / "out/skyline.png").read_bytes() == fake_png
    assert vid_res["status"] == "ok"
    assert (tmp_path / "out/fly.mp4").read_bytes() == fake_mp4


@pytest.mark.asyncio
async def test_gemini_interactions_image_and_video_adapters(monkeypatch, tmp_path):
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    monkeypatch.setenv("GEMINI_API_KEY", "test-gemini-media-key")
    fake_png = b"\x89PNG\r\n\x1a\nimage-bytes"
    fake_mp4 = b"\x00\x00\x00\x18ftypisomvideo-bytes"

    image_response = MagicMock()
    image_response.is_error = False
    image_response.json.return_value = {
        "status": "completed",
        "output_image": {"data": base64.b64encode(fake_png).decode("ascii")},
    }
    video_response = MagicMock()
    video_response.is_error = False
    video_response.json.return_value = {
        "status": "completed",
        "id": "gemini-interaction-1",
        "output_video": {"data": base64.b64encode(fake_mp4).decode("ascii")},
    }
    mock_client = AsyncMock()
    mock_client.__aenter__.return_value = mock_client
    mock_client.__aexit__.return_value = None
    mock_client.post.side_effect = [image_response, video_response]
    cleanup_response = MagicMock()
    cleanup_response.is_error = False
    cleanup_response.status_code = 204
    mock_client.delete.return_value = cleanup_response

    with patch(
        "app.deepspace.services.integrations.media.media_gen.httpx.AsyncClient",
        return_value=mock_client,
    ):
        image_result = await generate_image(
            "A blue mountain", workspace_root=tmp_path, size="1536x1024"
        )
        video_result = await generate_video(
            "Ocean waves at sunset",
            workspace_root=tmp_path,
            duration=5,
            aspect="16:9",
        )

    assert image_result["provider"] == "google"
    assert image_result["model"] == "gemini-nano-banana-2.1"
    assert (tmp_path / image_result["path"]).read_bytes() == fake_png
    assert video_result["provider"] == "google"
    assert video_result["model"] == "gemini-omni-1.2-flash"
    assert (tmp_path / video_result["path"]).read_bytes() == fake_mp4
    image_call, video_call = mock_client.post.await_args_list
    assert image_call.args[0] == "https://generativelanguage.googleapis.com/v1beta/interactions"
    assert image_call.kwargs["headers"]["x-goog-api-key"] == "test-gemini-media-key"
    assert image_call.kwargs["json"]["model"] == "gemini-nano-banana-2.1"
    assert image_call.kwargs["json"]["response_format"] == {
        "type": "image",
        "aspect_ratio": "3:2",
        "image_size": "2K",
    }
    assert video_call.kwargs["json"]["response_format"] == {
        "type": "video",
        "delivery": "uri",
        "duration": "5s",
        "aspect_ratio": "16:9",
        "resolution": "720p",
    }
    assert video_call.kwargs["json"]["store"] is True
    assert video_call.kwargs["json"]["background"] is False
    assert "generation_config" not in video_call.kwargs["json"]
    assert mock_client.delete.await_count == 1


@pytest.mark.asyncio
async def test_gemini_video_reference_is_encoded_as_image_to_video(monkeypatch, tmp_path):
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    monkeypatch.setenv("GEMINI_API_KEY", "test-gemini-media-key")
    frame = tmp_path / "opening.png"
    frame.write_bytes(b"\x89PNG\r\n\x1a\nframe")
    fake_mp4 = b"\x00\x00\x00\x18ftypisomvideo-bytes"
    response = MagicMock()
    response.is_error = False
    response.json.return_value = {
        "status": "completed",
        "output_video": {"data": base64.b64encode(fake_mp4).decode("ascii")},
    }
    mock_client = AsyncMock()
    mock_client.__aenter__.return_value = mock_client
    mock_client.__aexit__.return_value = None
    mock_client.post.return_value = response

    with patch(
        "app.deepspace.services.integrations.media.media_gen.httpx.AsyncClient",
        return_value=mock_client,
    ):
        result = await generate_video(
            "A mountain sunrise", workspace_root=tmp_path, start="opening.png"
        )

    assert result["status"] == "ok"
    payload = mock_client.post.await_args.kwargs["json"]
    assert payload["generation_config"] == {"video_config": {"task": "image_to_video"}}
    assert payload["input"][0]["type"] == "image"


@pytest.mark.asyncio
async def test_gemini_video_uri_waits_for_files_api_before_downloading(monkeypatch, tmp_path):
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    monkeypatch.setenv("GEMINI_API_KEY", "test-gemini-media-key")
    monkeypatch.setattr(media_gen.asyncio, "sleep", AsyncMock())
    fake_mp4 = b"\x00\x00\x00\x18ftypisomvideo-bytes"

    interaction = MagicMock()
    interaction.is_error = False
    interaction.json.return_value = {
        "status": "completed",
        "id": "gemini-interaction-uri",
        "output_video": {
            "uri": "https://generativelanguage.googleapis.com/v1beta/files/video-file-id"
        },
    }
    file_status = MagicMock()
    file_status.is_error = False
    file_status.json.return_value = {"state": "ACTIVE"}
    downloaded = MagicMock()
    downloaded.is_error = False
    downloaded.content = fake_mp4
    cleanup = MagicMock()
    cleanup.is_error = False
    cleanup.status_code = 204

    mock_client = AsyncMock()
    mock_client.__aenter__.return_value = mock_client
    mock_client.__aexit__.return_value = None
    mock_client.post.return_value = interaction
    mock_client.get.side_effect = [file_status, downloaded]
    mock_client.delete.return_value = cleanup

    with patch(
        "app.deepspace.services.integrations.media.media_gen.httpx.AsyncClient",
        return_value=mock_client,
    ):
        result = await generate_video("A slow ocean wave", workspace_root=tmp_path)

    assert result["status"] == "ok"
    assert (tmp_path / result["path"]).read_bytes() == fake_mp4
    assert [call.args[0] for call in mock_client.get.await_args_list] == [
        "https://generativelanguage.googleapis.com/v1beta/files/video-file-id",
        "https://generativelanguage.googleapis.com/v1beta/files/video-file-id:download?alt=media",
    ]


@pytest.mark.asyncio
async def test_video_generation_rejects_silent_output_instead_of_ignoring_option(tmp_path):
    with pytest.raises(MediaGenError) as exc:
        await generate_video("A quiet ocean", workspace_root=tmp_path, sound=False)

    assert exc.value.code == "VIDEO_OPTION_UNSUPPORTED"


@pytest.mark.asyncio
async def test_openai_video_duration_is_validated_before_network_call(monkeypatch, tmp_path):
    monkeypatch.setenv("OPENAI_API_KEY", "test-openai-media-key")
    with pytest.raises(MediaGenError) as exc:
        await generate_video("A short clip", workspace_root=tmp_path, duration=5)

    assert exc.value.code == "VIDEO_DURATION_UNSUPPORTED"


@pytest.mark.asyncio
async def test_video_path_requires_video_extension_before_network_call(monkeypatch, tmp_path):
    monkeypatch.setenv("OPENAI_API_KEY", "test-openai-media-key")
    with pytest.raises(MediaGenError) as exc:
        await generate_video("A short clip", workspace_root=tmp_path, path="output.png")

    assert exc.value.code == "MEDIA_PATH_INVALID"


def test_media_provider_configs_are_user_scoped_and_never_return_credentials(monkeypatch):
    tenant_id = uuid.uuid4()
    user_id = uuid.uuid4()
    provider_id = uuid.uuid4()
    configured = SimpleNamespace(
        id=provider_id,
        enabled=True,
        provider_type="custom",
        display_name="Personal media service",
        metadata_json={
            "media_generation": {
                "protocol": "openai_compatible",
                "models": {
                    "image": ["image-model-x", "image-model-z"],
                    "video": ["video-model-y", "video-model-q"],
                },
            }
        },
        api_base_url="https://media.example/v1",
        priority=4,
        auth_mode="api_key",
    )
    list_call: dict[str, Any] = {}

    class FakeConfigs:
        def __init__(self, _db):
            pass

        def list_by_tenant(self, **kwargs):
            list_call.update(kwargs)
            return [configured]

    class FakeSecrets:
        def __init__(self, _db):
            pass

        def get_secret_value(self, **kwargs):
            assert kwargs == {
                "tenant_id": tenant_id,
                "provider_config_id": provider_id,
                "secret_type": "api_key",
            }
            return "private-test-provider-key"

    monkeypatch.setattr(media_gen, "ProviderConfigsRepository", FakeConfigs)
    monkeypatch.setattr(media_gen, "ProviderSecretService", FakeSecrets)
    status = media_gen.get_media_generation_status(
        Settings(), db=object(), tenant_id=tenant_id, user_id=user_id
    )

    assert list_call == {"tenant_id": tenant_id, "owner_user_id": user_id}
    assert status["image_available"] is True
    assert status["video_available"] is True
    assert status["providers"][0]["provider_config_id"] == str(provider_id)
    assert status["providers"][0]["image_model"] == "image-model-x"
    assert status["providers"][0]["image_models"] == ["image-model-x", "image-model-z"]
    assert status["providers"][0]["video_models"] == ["video-model-y", "video-model-q"]
    assert "private-test-provider-key" not in repr(status)


def test_media_model_selection_matches_the_configured_provider_and_model():
    first = media_gen.MediaProvider(
        config_id="openai-config",
        name="OpenAI",
        provider_type="openai",
        protocol="openai",
        base_url="https://api.openai.com/v1",
        api_key="test-openai-key",
        image_model="gpt-image-2",
        video_model="sora-2",
        priority=1,
        image_models=("gpt-image-2",),
        video_models=("sora-2",),
    )
    second = media_gen.MediaProvider(
        config_id="google-config",
        name="Google Gemini",
        provider_type="google",
        protocol="gemini_interactions",
        base_url=media_gen.GOOGLE_DEFAULT_BASE_URL,
        api_key="test-google-key",
        image_model="gemini-nano-banana-2.1",
        video_model="gemini-omni-1.2-flash",
        priority=2,
        image_models=("gemini-nano-banana-2.1",),
        video_models=("gemini-omni-1.2-flash",),
    )

    selected, selected_model = media_gen._select_provider(
        providers=[first, second],
        kind="image",
        provider_config_id=None,
        model="gemini-nano-banana-2.1",
    )

    assert selected is second
    assert selected_model == "gemini-nano-banana-2.1"
    with pytest.raises(MediaGenError) as exc:
        media_gen._select_provider(
            providers=[first, second],
            kind="image",
            provider_config_id=None,
            model="unconfigured-image-model",
        )
    assert exc.value.code == "MEDIA_PROVIDER_UNAVAILABLE"


def test_media_api_resolves_only_the_requested_account_workspace(monkeypatch, tmp_path):
    from app.deepspace.api.workspace import media as media_api

    auth = SimpleNamespace(tenant_id=uuid.uuid4(), user_id=uuid.uuid4())
    settings = Settings()
    calls: list[tuple[object, object, object, object]] = []

    def fake_workspace_root(config, tenant_id, user_id, workspace_id):
        calls.append((config, tenant_id, user_id, workspace_id))
        return tmp_path

    monkeypatch.setattr(media_api, "workspace_root_for", fake_workspace_root)

    assert media_api._resolve_root(object(), auth, settings, "my-project") == tmp_path
    assert calls == [(settings, auth.tenant_id, auth.user_id, "my-project")]


# ---------------------------------------------------------------------------
# 2. Multi-File apply_patch Tool
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_multi_file_apply_patch_add_update_move_delete(tmp_path):
    (tmp_path / "keep.txt").write_text("line1\nold\nline3\n", encoding="utf-8")
    (tmp_path / "obsolete.txt").write_text("bye\n", encoding="utf-8")
    (tmp_path / "rename_me.txt").write_text("alpha\n", encoding="utf-8")

    patch_text = """*** Begin Patch
*** Add File: created.txt
+hello world
*** Update File: keep.txt
@@
 line1
-old
+new
 line3
*** Update File: rename_me.txt
*** Move to: moved/renamed.txt
@@
-alpha
+beta
*** Delete File: obsolete.txt
*** End Patch"""

    ctx = _make_context(tmp_path)
    _mark_patch_sources_observed(ctx, "keep.txt", "obsolete.txt", "rename_me.txt")
    res = await _apply_patch({"patch_text": patch_text}, ctx)
    assert res["status"] == "ok", res
    assert res["files_changed"] == 4
    assert "created.txt" in res["added"]
    assert "keep.txt" in res["updated"]
    assert "obsolete.txt" in res["deleted"]
    assert {"from": "rename_me.txt", "to": "moved/renamed.txt"} in res["moved"]

    assert (tmp_path / "created.txt").read_text(encoding="utf-8") == "hello world\n"
    assert (tmp_path / "keep.txt").read_text(encoding="utf-8") == "line1\nnew\nline3\n"
    assert not (tmp_path / "obsolete.txt").exists()
    assert not (tmp_path / "rename_me.txt").exists()
    assert (tmp_path / "moved/renamed.txt").read_text(encoding="utf-8") == "beta\n"


@pytest.mark.asyncio
async def test_apply_patch_refuses_escape_outside_workspace(tmp_path):
    ctx = _make_context(tmp_path)
    bad_patch = """*** Begin Patch
*** Add File: ../escape.txt
+nope
*** End Patch"""
    res = await _apply_patch({"patch_text": bad_patch}, ctx)
    assert res["status"] == "error"


@pytest.mark.asyncio
async def test_apply_patch_parse_error_includes_recovery_instructions(tmp_path):
    ctx = _make_context(tmp_path)
    res = await _apply_patch({"patch_text": "just a description, no diff"}, ctx)

    assert res["error_code"] == "PATCH_PARSE_ERROR"
    assert res["retryable"] is True
    assert "Add File" in res["recovery_hint"]
    assert list(tmp_path.iterdir()) == []


@pytest.mark.asyncio
async def test_apply_patch_accepts_standard_unified_diff_end_to_end(tmp_path):
    target = tmp_path / "sample.txt"
    target.write_text("old line\n", encoding="utf-8")
    ctx = _make_context(tmp_path)
    _mark_patch_sources_observed(ctx, "sample.txt")
    patch_text = """--- a/sample.txt
+++ b/sample.txt
@@ -1 +1 @@
-old line
+new line
"""

    res = await _apply_patch({"patch_text": patch_text}, ctx)

    assert res["status"] == "ok", res
    assert target.read_text(encoding="utf-8") == "new line\n"


@pytest.mark.asyncio
async def test_apply_patch_missing_target_explains_workspace_and_add_semantics(tmp_path):
    ctx = _make_context(tmp_path)
    patch_text = """*** Begin Patch
*** Update File: test_fmt.py
@@
-old
+new
*** End Patch"""

    res = await _apply_patch({"patch_text": patch_text}, ctx)

    assert res["error_code"] == "PATCH_FILE_NOT_FOUND"
    assert res["path"] == "test_fmt.py"
    assert "workspace-relative path" in res["recovery_hint"]
    assert list(tmp_path.iterdir()) == []


@pytest.mark.asyncio
async def test_apply_patch_add_refuses_to_overwrite_existing_file(tmp_path):
    target = tmp_path / "existing.txt"
    target.write_text("keep this\n", encoding="utf-8")
    ctx = _make_context(tmp_path)
    patch_text = """*** Begin Patch
*** Add File: existing.txt
+replace this
*** End Patch"""

    res = await _apply_patch({"patch_text": patch_text}, ctx)

    assert res["error_code"] == "PATCH_FILE_ALREADY_EXISTS"
    assert target.read_text(encoding="utf-8") == "keep this\n"


@pytest.mark.asyncio
async def test_apply_patch_move_refuses_to_overwrite_existing_destination(tmp_path):
    source = tmp_path / "source.txt"
    destination = tmp_path / "destination.txt"
    source.write_text("source contents\n", encoding="utf-8")
    destination.write_text("preserve destination\n", encoding="utf-8")
    ctx = _make_context(tmp_path)
    patch_text = """*** Begin Patch
*** Update File: source.txt
*** Move to: destination.txt
@@
-source contents
+updated contents
*** End Patch"""

    res = await _apply_patch({"patch_text": patch_text}, ctx)

    assert res["error_code"] == "PATCH_MOVE_TARGET_EXISTS"
    assert source.read_text(encoding="utf-8") == "source contents\n"
    assert destination.read_text(encoding="utf-8") == "preserve destination\n"


@pytest.mark.asyncio
async def test_apply_patch_rolls_back_all_files_after_caught_failure(monkeypatch, tmp_path):
    first = tmp_path / "first.txt"
    first.write_text("before\n", encoding="utf-8")
    ctx = _make_context(tmp_path)
    _mark_patch_sources_observed(ctx, "first.txt")
    patch_text = """*** Begin Patch
*** Update File: first.txt
@@
-before
+after
*** Add File: second.txt
+created
*** End Patch"""

    async def fail_on_second_format(path, *, workspace_root=None):
        if path.name == "second.txt":
            raise RuntimeError("simulated formatter boundary failure")

    monkeypatch.setattr(patch_tool, "format_file_if_enabled", fail_on_second_format)
    res = await _apply_patch({"patch_text": patch_text}, ctx)

    assert res["error_code"] == "PATCH_TRANSACTION_FAILED"
    assert res["retryable"] is True
    assert first.read_text(encoding="utf-8") == "before\n"
    assert not (tmp_path / "second.txt").exists()


# ---------------------------------------------------------------------------
# 3. Persistent Daemonized PTYs
# ---------------------------------------------------------------------------


def test_pty_daemon_persistence_and_scrollback(monkeypatch, tmp_path):
    monkeypatch.setenv("AVERQEL_HOME", str(tmp_path / "averqel_home"))
    settings = Settings()

    rec = pty_daemon.PersistedPTYRecord(
        session_id="pty-test-1",
        tenant_id="t-1",
        user_id="u-1",
        conversation_id="conv-1",
        shell="bash",
        cwd=str(tmp_path),
        pid=999999,
        pty=True,
        created_at="2026-11-30T00:00:00+00:00",
        last_used_at="2026-11-30T00:00:00+00:00",
    )
    pty_daemon.register_pty_session(rec, settings=settings)
    pty_daemon.append_pty_log("pty-test-1", "$ echo hi\nhi\n", settings=settings)

    listed = pty_daemon.list_persisted_pty_sessions(
        tenant_id="t-1",
        user_id="u-1",
        conversation_id="conv-1",
        settings=settings,
    )
    assert len(listed) == 1
    assert listed[0]["session_id"] == "pty-test-1"
    assert pty_daemon.read_pty_log("pty-test-1", settings=settings) == "$ echo hi\nhi\n"

    assert pty_daemon.unregister_pty_session("pty-test-1", settings=settings) is True
    assert (
        pty_daemon.list_persisted_pty_sessions(
            tenant_id="t-1",
            user_id="u-1",
            conversation_id="conv-1",
            settings=settings,
        )
        == []
    )


# ---------------------------------------------------------------------------
# 4. Official Figma Plugin & Tool Registration
# ---------------------------------------------------------------------------


def test_figma_plugin_and_native_tools():
    manifests = plugin_registry().refresh()
    figma_manifest = next((m for m in manifests if m.id == "figma"), None)
    assert figma_manifest is not None
    assert figma_manifest.enabled_by_default is True

    guide_res = figma_connect_guide(
        {
            "workflow": "design-to-code",
            "figma_url": "https://www.figma.com/design/AbCdEf12345/App?node-id=12-34",
        },
        None,
    )
    assert guide_res["status"] == "ok"
    assert guide_res["mcp_server"]["url"] == FIGMA_MCP_URL
    assert guide_res["parsed_url"]["file_key"] == "AbCdEf12345"
    assert guide_res["parsed_url"]["node_id"] == "12:34"

    names = {spec.name for spec in NATIVE_TOOL_SPECS}
    assert {"apply_patch", "generate_image", "generate_video", "media_models"} <= names
