from __future__ import annotations

import base64
import os
import shutil
import subprocess
import tempfile
import uuid
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import httpx
from sqlalchemy.orm import Session

from app.core.config import Settings, get_settings
from app.providers.repositories.provider_configs import ProviderConfigsRepository
from app.providers.services.management.provider_secret_crypto import ProviderSecretCryptoError
from app.providers.services.management.provider_secret_service import ProviderSecretService

MAX_AUDIO_TRANSCRIPTION_BYTES = 25 * 1024 * 1024
DEFAULT_OPENAI_STT_MODEL = "whisper-1"
DEFAULT_OPENAI_BASE_URL = "https://api.openai.com/v1"
DEFAULT_GEMINI_BASE_URL = "https://generativelanguage.googleapis.com/v1beta"


@dataclass(frozen=True, slots=True)
class AudioSttProvider:
    name: str
    protocol: str
    model: str
    base_url: str
    api_key: str


class AudioTranscriptionError(Exception):
    """Raised when audio transcription fails or no STT provider is available."""

    def __init__(self, code: str, message: str, *, status_code: int = 400) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.status_code = status_code


def _resolve_env_provider(settings: Settings | None) -> AudioSttProvider | None:
    resolved = settings or get_settings()
    api_key = getattr(resolved, "openai_api_key", None) or os.environ.get("OPENAI_API_KEY")
    base_url = (
        getattr(resolved, "openai_base_url", None)
        or os.environ.get("OPENAI_BASE_URL")
        or DEFAULT_OPENAI_BASE_URL
    )
    cleaned_key = str(api_key).strip() if api_key else ""
    if cleaned_key:
        return AudioSttProvider(
            name="openai",
            protocol="openai_transcriptions",
            model=DEFAULT_OPENAI_STT_MODEL,
            base_url=str(base_url).strip().rstrip("/") or DEFAULT_OPENAI_BASE_URL,
            api_key=cleaned_key,
        )
    gemini_key = os.environ.get("GEMINI_API_KEY", "").strip()
    gemini_model = os.environ.get("GEMINI_STT_MODEL", "").strip()
    if gemini_key and gemini_model:
        gemini_base = os.environ.get("GEMINI_API_BASE_URL", "").strip().rstrip("/")
        return AudioSttProvider(
            name="google",
            protocol="gemini_audio",
            model=gemini_model,
            base_url=gemini_base or DEFAULT_GEMINI_BASE_URL,
            api_key=gemini_key,
        )
    return None


def _resolve_db_provider(
    *,
    db: Session,
    tenant_id: uuid.UUID,
    user_id: uuid.UUID | None,
) -> AudioSttProvider | None:
    configs = ProviderConfigsRepository(db).list_by_tenant(
        tenant_id=tenant_id,
        owner_user_id=user_id,
    )
    secrets = ProviderSecretService(db)
    for cfg in configs:
        if not cfg.enabled or cfg.provider_type not in {"openai", "google"}:
            continue
        if cfg.auth_mode in {"none", "local_no_key"}:
            continue
        try:
            key = secrets.get_secret_value(
                tenant_id=tenant_id,
                provider_config_id=cfg.id,
                secret_type="api_key",
            )
        except ProviderSecretCryptoError:
            key = None
        if not key:
            continue
        if cfg.provider_type == "openai":
            return AudioSttProvider(
                name="openai",
                protocol="openai_transcriptions",
                model=DEFAULT_OPENAI_STT_MODEL,
                base_url=(cfg.api_base_url or DEFAULT_OPENAI_BASE_URL).rstrip("/"),
                api_key=key,
            )
        model_name = (cfg.default_chat_model or "").strip()
        if model_name:
            return AudioSttProvider(
                name="google",
                protocol="gemini_audio",
                model=model_name,
                base_url=(cfg.api_base_url or DEFAULT_GEMINI_BASE_URL).rstrip("/"),
                api_key=key,
            )
    return None


def _transcribe_openai(
    *,
    provider: AudioSttProvider,
    payload: bytes,
    filename: str,
    content_type: str,
    language: str | None = None,
) -> dict[str, Any]:
    data: dict[str, str] = {"model": provider.model}
    if language:
        data["language"] = language
    with httpx.Client(timeout=120.0) as client:
        resp = client.post(
            f"{provider.base_url}/audio/transcriptions",
            headers={"Authorization": f"Bearer {provider.api_key}"},
            data=data,
            files={"file": (filename, payload, content_type)},
        )
    if resp.status_code >= 400:
        raise AudioTranscriptionError(
            "VOICE_TRANSCRIPTION_FAILED",
            f"OpenAI transcription failed (HTTP {resp.status_code}).",
            status_code=502,
        )
    body = resp.json()
    text = str(body.get("text") or "").strip()
    if not text:
        raise AudioTranscriptionError(
            "VOICE_EMPTY_TRANSCRIPT",
            "Audio transcription returned empty text.",
            status_code=422,
        )
    return {"text": text, "provider": provider.name, "model": provider.model}


def _transcribe_gemini(
    *,
    provider: AudioSttProvider,
    payload: bytes,
    content_type: str,
) -> dict[str, Any]:
    encoded = base64.b64encode(payload).decode("ascii")
    with httpx.Client(timeout=120.0) as client:
        resp = client.post(
            f"{provider.base_url}/models/{provider.model}:generateContent",
            headers={"x-goog-api-key": provider.api_key},
            json={
                "contents": [
                    {
                        "parts": [
                            {
                                "text": "Transcribe the speech in this audio accurately. Return only the spoken words."
                            },
                            {"inline_data": {"mime_type": content_type, "data": encoded}},
                        ]
                    }
                ]
            },
        )
    if resp.status_code >= 400:
        raise AudioTranscriptionError(
            "VOICE_TRANSCRIPTION_FAILED",
            f"Gemini audio transcription failed (HTTP {resp.status_code}).",
            status_code=502,
        )
    candidates = resp.json().get("candidates") or []
    parts = (candidates[0].get("content") or {}).get("parts", []) if candidates else []
    text = " ".join(str(p.get("text") or "").strip() for p in parts if isinstance(p, dict)).strip()
    if not text:
        raise AudioTranscriptionError(
            "VOICE_EMPTY_TRANSCRIPT",
            "Audio transcription returned empty text.",
            status_code=422,
        )
    return {"text": text, "provider": provider.name, "model": provider.model}


def _transcribe_local_whisper(
    *,
    whisper_bin: str,
    payload: bytes,
    filename: str,
    language: str | None = None,
) -> dict[str, Any]:
    suffix = Path(filename).suffix or ".webm"
    with tempfile.TemporaryDirectory(prefix="averqel-stt-") as tmp_dir:
        tmp_path = Path(tmp_dir)
        audio_path = tmp_path / f"input{suffix}"
        audio_path.write_bytes(payload)
        cmd = [
            whisper_bin,
            str(audio_path),
            "--model",
            os.environ.get("AVERQEL_LOCAL_WHISPER_MODEL", "base"),
            "--output_format",
            "txt",
            "--output_dir",
            str(tmp_path),
        ]
        if language:
            cmd.extend(["--language", language])
        proc = subprocess.run(cmd, capture_output=True, text=True, timeout=180, check=False)
        if proc.returncode != 0:
            raise AudioTranscriptionError(
                "VOICE_TRANSCRIPTION_FAILED",
                "Local whisper transcription failed.",
                status_code=502,
            )
        txt_file = tmp_path / "input.txt"
        text = (
            txt_file.read_text(encoding="utf-8", errors="replace").strip()
            if txt_file.is_file()
            else ""
        )
        if not text:
            raise AudioTranscriptionError(
                "VOICE_EMPTY_TRANSCRIPT",
                "Local whisper returned empty transcript.",
                status_code=422,
            )
        return {"text": text, "provider": "local_whisper", "model": "whisper"}


def transcribe_audio_bytes(
    *,
    payload: bytes,
    filename: str,
    content_type: str = "audio/mpeg",
    language: str | None = None,
    db: Session | None = None,
    tenant_id: uuid.UUID | None = None,
    user_id: uuid.UUID | None = None,
    settings: Settings | None = None,
) -> dict[str, Any]:
    """Transcribe audio bytes using OpenAI/Gemini STT or local whisper CLI."""
    if not payload:
        raise AudioTranscriptionError(
            "VOICE_EMPTY_AUDIO", "Audio payload is empty.", status_code=400
        )
    if len(payload) > MAX_AUDIO_TRANSCRIPTION_BYTES:
        raise AudioTranscriptionError(
            "VOICE_AUDIO_TOO_LARGE",
            f"Audio exceeds {MAX_AUDIO_TRANSCRIPTION_BYTES // (1024 * 1024)} MiB limit.",
            status_code=413,
        )

    provider: AudioSttProvider | None = None
    if db is not None and tenant_id is not None:
        provider = _resolve_db_provider(db=db, tenant_id=tenant_id, user_id=user_id)
    if provider is None:
        provider = _resolve_env_provider(settings)

    if provider is not None:
        if provider.protocol == "gemini_audio":
            return _transcribe_gemini(provider=provider, payload=payload, content_type=content_type)
        return _transcribe_openai(
            provider=provider,
            payload=payload,
            filename=filename,
            content_type=content_type,
            language=language,
        )

    whisper_bin = shutil.which("whisper")
    if whisper_bin:
        return _transcribe_local_whisper(
            whisper_bin=whisper_bin,
            payload=payload,
            filename=filename,
            language=language,
        )

    raise AudioTranscriptionError(
        "VOICE_PROVIDER_UNAVAILABLE",
        "No audio transcription provider is configured. Add an OpenAI/Gemini provider key or install local whisper.",
        status_code=503,
    )
