from __future__ import annotations

import base64
import io
import uuid
from types import SimpleNamespace

import pytest
from starlette.datastructures import Headers

from app.core.config import Settings
from app.deepspace.api.integrations import voice as voice_api
from app.deepspace.services.integrations.media import voice

pytestmark = pytest.mark.unit_no_db


def _provider_config(*, provider_type: str = "google") -> SimpleNamespace:
    return SimpleNamespace(
        id=uuid.UUID("6f2e79cf-5fa8-4210-9c88-36993420b835"),
        provider_type=provider_type,
        display_name="My Gemini",
        enabled=True,
        metadata_json={},
        default_chat_model="gemini-audio-model",
        auth_mode="api_key",
        api_base_url=None,
    )


def _mock_provider_repositories(monkeypatch, provider_config):
    requested_scope = {}

    class FakeConfigsRepository:
        def __init__(self, _db):
            pass

        def list_by_tenant(self, *, tenant_id, owner_user_id):
            requested_scope["tenant_id"] = tenant_id
            requested_scope["user_id"] = owner_user_id
            return [provider_config]

    class FakeSecretService:
        def __init__(self, _db):
            pass

        def get_secret_value(self, **kwargs):
            requested_scope["secret_scope"] = kwargs
            return "server-side-test-secret"

    monkeypatch.setattr(voice, "ProviderConfigsRepository", FakeConfigsRepository)
    monkeypatch.setattr(voice, "ProviderSecretService", FakeSecretService)
    return requested_scope


@pytest.mark.asyncio
async def test_saved_gemini_provider_transcribes_audio_with_tenant_scoped_secret(monkeypatch):
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    monkeypatch.delenv("GEMINI_STT_MODEL", raising=False)
    config = _provider_config()
    scope = _mock_provider_repositories(monkeypatch, config)
    tenant_id = uuid.uuid4()
    user_id = uuid.uuid4()
    request = {}

    class FakeResponse:
        status_code = 200

        @staticmethod
        def json():
            return {"candidates": [{"content": {"parts": [{"text": "  Turn on the lights.  "}]}}]}

    class FakeClient:
        async def __aenter__(self):
            return self

        async def __aexit__(self, *_args):
            return None

        async def post(self, url, **kwargs):
            request["url"] = url
            request.update(kwargs)
            return FakeResponse()

    monkeypatch.setattr(voice.httpx, "AsyncClient", lambda **_kwargs: FakeClient())
    result = await voice.transcribe_audio(
        b"fake-webm-audio",
        filename="dictation.webm",
        content_type="audio/webm;codecs=opus",
        settings=Settings(),
        db=object(),
        tenant_id=tenant_id,
        user_id=user_id,
    )

    assert result == {
        "text": "Turn on the lights.",
        "provider": "My Gemini",
        "model": "gemini-audio-model",
    }
    assert scope["tenant_id"] == tenant_id
    assert scope["user_id"] == user_id
    assert scope["secret_scope"]["tenant_id"] == tenant_id
    assert request["url"].endswith("/models/gemini-audio-model:generateContent")
    assert request["headers"]["x-goog-api-key"] == "server-side-test-secret"
    assert "server-side-test-secret" not in request["url"]
    audio_part = request["json"]["contents"][0]["parts"][1]["inlineData"]
    assert audio_part["mimeType"] == "audio/webm"
    assert base64.b64decode(audio_part["data"]) == b"fake-webm-audio"


@pytest.mark.asyncio
async def test_transcribe_route_passes_authenticated_tenant_and_user(monkeypatch):
    tenant_id = uuid.uuid4()
    user_id = uuid.uuid4()
    auth = SimpleNamespace(tenant_id=tenant_id, user_id=user_id)
    captured = {}

    async def fake_transcribe(audio_bytes, **kwargs):
        captured["audio_bytes"] = audio_bytes
        captured.update(kwargs)
        return {"text": "hello", "provider": "My Gemini", "model": "gemini-audio-model"}

    monkeypatch.setattr(voice_api, "transcribe_audio", fake_transcribe)
    upload = voice_api.UploadFile(
        filename="dictation.webm",
        file=io.BytesIO(b"audio-data"),
        headers=Headers({"content-type": "audio/webm"}),
    )

    result = await voice_api.voice_transcribe(
        auth=auth,
        _perm=None,
        settings=Settings(),
        db=object(),
        file=upload,
    )

    assert result["text"] == "hello"
    assert captured["audio_bytes"] == b"audio-data"
    assert captured["tenant_id"] == tenant_id
    assert captured["user_id"] == user_id
    assert captured["content_type"] == "audio/webm"


@pytest.mark.asyncio
async def test_no_provider_reports_actionable_unavailable_status_and_error(monkeypatch):
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    monkeypatch.delenv("GEMINI_STT_MODEL", raising=False)
    monkeypatch.setattr(voice.shutil, "which", lambda _name: None)
    monkeypatch.setattr(
        "app.deepspace.services.integrations.media.voice_sherpa.is_sherpa_available", lambda: False
    )

    assert voice.get_voice_status(Settings()) == {
        "available": False,
        "provider": None,
        "model": None,
        "model_ready": False,
        "streaming": False,
    }
    with pytest.raises(voice.VoiceError) as caught:
        await voice.transcribe_audio(b"audio", settings=Settings())
    assert caught.value.code == "VOICE_PROVIDER_UNAVAILABLE"
    assert caught.value.status_code == 503
    assert "Add an OpenAI or Google provider" in caught.value.message
