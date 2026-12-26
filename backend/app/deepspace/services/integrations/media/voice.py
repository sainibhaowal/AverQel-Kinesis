"""Voice input / audio dictation transcription service for DeepSpace.

Supports:
1. OpenAI-compatible ``/audio/transcriptions`` endpoint when an OpenAI API key
   is configured in settings or ``OPENAI_API_KEY``.
2. Local ``whisper`` CLI fallback when installed on PATH.

When neither provider is available, raises ``VoiceError`` with
``VOICE_PROVIDER_UNAVAILABLE`` (HTTP 503) so the UI can surface a clear message.
"""

from __future__ import annotations

import asyncio
import base64
import os
import shutil
import subprocess
import tempfile
import uuid
from dataclasses import dataclass
from pathlib import Path
from typing import Any
from urllib.parse import quote

import httpx
from sqlalchemy.orm import Session

from app.core.config import Settings, get_settings
from app.providers.repositories.provider_configs import ProviderConfigsRepository
from app.providers.services.management.provider_secret_crypto import ProviderSecretCryptoError
from app.providers.services.management.provider_secret_service import ProviderSecretService

MAX_VOICE_AUDIO_BYTES = 25 * 1024 * 1024  # 25 MiB
DEFAULT_OPENAI_STT_MODEL = "whisper-1"
DEFAULT_OPENAI_BASE_URL = "https://api.openai.com/v1"
DEFAULT_GEMINI_BASE_URL = "https://generativelanguage.googleapis.com/v1beta"
DEFAULT_GEMINI_PROMPT = (
    "Transcribe the speech in this audio accurately. Return only the spoken words."
)


@dataclass(frozen=True, slots=True)
class VoiceProvider:
    name: str
    protocol: str
    model: str
    base_url: str
    api_key: str
    config_id: str | None = None


class VoiceError(Exception):
    """Raised when voice transcription fails or no provider is configured."""

    def __init__(self, code: str, message: str, *, status_code: int = 400) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.status_code = status_code


def _resolve_environment_provider(
    settings: Settings | None,
    *,
    blocked_types: set[str] | None = None,
) -> VoiceProvider | None:
    blocked = blocked_types or set()
    resolved = settings or get_settings()
    api_key = getattr(resolved, "openai_api_key", None) or os.environ.get("OPENAI_API_KEY")
    base_url = (
        getattr(resolved, "openai_base_url", None)
        or os.environ.get("OPENAI_BASE_URL")
        or DEFAULT_OPENAI_BASE_URL
    )
    cleaned_key = str(api_key).strip() if api_key else None
    if cleaned_key and "openai" not in blocked:
        return VoiceProvider(
            name="openai",
            protocol="openai_transcriptions",
            model=DEFAULT_OPENAI_STT_MODEL,
            base_url=str(base_url).strip().rstrip("/") or DEFAULT_OPENAI_BASE_URL,
            api_key=cleaned_key,
        )

    gemini_key = os.environ.get("GEMINI_API_KEY", "").strip()
    gemini_model = os.environ.get("GEMINI_STT_MODEL", "").strip()
    if gemini_key and gemini_model and "google" not in blocked:
        gemini_base = os.environ.get("GEMINI_API_BASE_URL", "").strip().rstrip("/")
        return VoiceProvider(
            name="google",
            protocol="gemini_audio",
            model=gemini_model,
            base_url=gemini_base or DEFAULT_GEMINI_BASE_URL,
            api_key=gemini_key,
        )
    return None


def _resolve_configured_provider(
    *,
    db: Session,
    tenant_id: uuid.UUID,
    user_id: uuid.UUID,
) -> tuple[VoiceProvider | None, set[str]]:
    configs = ProviderConfigsRepository(db).list_by_tenant(
        tenant_id=tenant_id,
        owner_user_id=user_id,
    )
    secrets: ProviderSecretService | None = None
    configured_types = {str(config.provider_type or "").casefold() for config in configs}
    for config in configs:
        if not config.enabled:
            continue
        provider_type = str(config.provider_type or "").casefold()
        metadata = dict(config.metadata_json or {})
        raw_stt = metadata.get("speech_to_text")
        stt = raw_stt if isinstance(raw_stt, dict) else {}
        if stt.get("enabled", True) is False:
            continue

        protocol = str(stt.get("protocol") or "").casefold()
        if provider_type == "google":
            protocol = protocol or "gemini_audio"
            model = str(stt.get("model") or config.default_chat_model or "").strip()
        elif provider_type == "openai":
            protocol = protocol or "openai_transcriptions"
            model = str(stt.get("model") or DEFAULT_OPENAI_STT_MODEL).strip()
        elif protocol in {"openai_compatible", "openai_transcriptions"}:
            protocol = "openai_transcriptions"
            model = str(stt.get("model") or "").strip()
        else:
            continue

        if protocol not in {"gemini_audio", "openai_transcriptions"} or not model:
            continue
        if config.auth_mode in {"none", "local_no_key"}:
            continue
        try:
            if secrets is None:
                secrets = ProviderSecretService(db)
            api_key = secrets.get_secret_value(
                tenant_id=tenant_id,
                provider_config_id=config.id,
                secret_type="api_key",
            )
        except ProviderSecretCryptoError:
            api_key = None
        if not api_key:
            continue

        if protocol == "gemini_audio":
            base_url = str(config.api_base_url or "").strip().rstrip("/") or DEFAULT_GEMINI_BASE_URL
        else:
            base_url = str(config.api_base_url or "").strip().rstrip("/") or DEFAULT_OPENAI_BASE_URL
        return (
            VoiceProvider(
                name=str(config.display_name or provider_type),
                protocol=protocol,
                model=model,
                base_url=base_url,
                api_key=api_key,
                config_id=str(config.id),
            ),
            configured_types,
        )
    return None, configured_types


def _resolve_voice_provider(
    settings: Settings | None,
    *,
    db: Session | None = None,
    tenant_id: uuid.UUID | None = None,
    user_id: uuid.UUID | None = None,
) -> VoiceProvider | None:
    blocked_types: set[str] = set()
    if db is not None and tenant_id is not None and user_id is not None:
        configured, blocked_types = _resolve_configured_provider(
            db=db, tenant_id=tenant_id, user_id=user_id
        )
        if configured:
            return configured
    environment_provider = _resolve_environment_provider(settings, blocked_types=blocked_types)
    if environment_provider:
        return environment_provider
    return None


def get_voice_status(
    settings: Settings | None = None,
    *,
    db: Session | None = None,
    tenant_id: uuid.UUID | None = None,
    user_id: uuid.UUID | None = None,
) -> dict[str, Any]:
    """Return whether voice dictation is currently available and which provider will run."""
    from app.deepspace.services.integrations.media.voice_sherpa import (
        SHERPA_MODEL_NAME,
        is_sherpa_available,
        is_sherpa_model_ready,
    )

    if is_sherpa_available():
        return {
            "available": True,
            "provider": "sherpa-onnx",
            "model": SHERPA_MODEL_NAME,
            "streaming": True,
            "model_ready": is_sherpa_model_ready(settings),
        }
    provider = _resolve_voice_provider(settings, db=db, tenant_id=tenant_id, user_id=user_id)
    if provider:
        return {
            "available": True,
            "provider": provider.name,
            "model": provider.model,
            "streaming": False,
            "model_ready": True,
        }
    whisper_bin = shutil.which("whisper")
    if whisper_bin:
        return {
            "available": True,
            "provider": "local_whisper",
            "model": "base",
            "streaming": False,
            "model_ready": True,
        }
    return {
        "available": False,
        "provider": None,
        "model": None,
        "streaming": False,
        "model_ready": False,
    }


def _transcribe_with_local_whisper_sync(
    whisper_bin: str,
    audio_bytes: bytes,
    filename: str,
    language: str | None,
) -> str:
    safe_name = Path(filename).name or "audio.webm"
    with tempfile.TemporaryDirectory(prefix="averqel-voice-") as tmp_dir:
        tmp_path = Path(tmp_dir)
        audio_path = tmp_path / safe_name
        audio_path.write_bytes(audio_bytes)

        cmd = [
            whisper_bin,
            str(audio_path),
            "--model",
            "base",
            "--output_format",
            "txt",
            "--output_dir",
            str(tmp_path),
        ]
        if language and language.strip():
            cmd.extend(["--language", language.strip()])

        completed = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            timeout=120,
            shell=False,
            check=False,
        )
        if completed.returncode != 0:
            detail = (completed.stderr or completed.stdout or "").strip() or "whisper failed"
            raise VoiceError("VOICE_TRANSCRIPTION_FAILED", detail, status_code=502)

        txt_path = tmp_path / f"{audio_path.stem}.txt"
        if not txt_path.is_file():
            raise VoiceError(
                "VOICE_TRANSCRIPTION_FAILED",
                "Local whisper completed without producing a transcript.",
                status_code=502,
            )
        return txt_path.read_text(encoding="utf-8", errors="replace").strip()


async def transcribe_audio(
    audio_bytes: bytes,
    *,
    filename: str = "audio.webm",
    content_type: str = "audio/webm",
    language: str | None = None,
    prompt: str | None = None,
    settings: Settings | None = None,
    db: Session | None = None,
    tenant_id: uuid.UUID | None = None,
    user_id: uuid.UUID | None = None,
) -> dict[str, Any]:
    """Transcribe recorded audio bytes into text."""
    if not audio_bytes:
        raise VoiceError("VOICE_EMPTY_AUDIO", "Audio recording is empty.", status_code=400)
    if len(audio_bytes) > MAX_VOICE_AUDIO_BYTES:
        raise VoiceError(
            "VOICE_AUDIO_TOO_LARGE",
            f"Audio exceeds {MAX_VOICE_AUDIO_BYTES // (1024 * 1024)} MiB limit.",
            status_code=413,
        )

    provider = _resolve_voice_provider(settings, db=db, tenant_id=tenant_id, user_id=user_id)
    if provider and provider.protocol == "openai_transcriptions":
        data: dict[str, str] = {"model": provider.model}
        if language and language.strip():
            data["language"] = language.strip()
        if prompt and prompt.strip():
            data["prompt"] = prompt.strip()

        async with httpx.AsyncClient(timeout=60.0) as client:
            try:
                response = await client.post(
                    f"{provider.base_url}/audio/transcriptions",
                    headers={"Authorization": f"Bearer {provider.api_key}"},
                    data=data,
                    files={
                        "file": (Path(filename).name or "audio.webm", audio_bytes, content_type)
                    },
                )
            except httpx.HTTPError as exc:
                raise VoiceError(
                    "VOICE_PROVIDER_ERROR",
                    "Could not reach the configured speech-to-text provider.",
                    status_code=502,
                ) from exc

        if response.status_code >= 400:
            raise VoiceError(
                "VOICE_PROVIDER_ERROR",
                f"Transcription provider returned HTTP {response.status_code}.",
                status_code=502,
            )
        try:
            payload = response.json()
            if not isinstance(payload, dict):
                raise ValueError("provider response must be an object")
            text = str(payload.get("text") or "").strip()
        except (TypeError, ValueError) as exc:
            raise VoiceError(
                "VOICE_PROVIDER_INVALID_RESPONSE",
                "The speech-to-text provider returned an unreadable response.",
                status_code=502,
            ) from exc
        return {
            "text": text,
            "provider": provider.name,
            "model": provider.model,
        }

    if provider and provider.protocol == "gemini_audio":
        request_prompt = prompt.strip() if prompt and prompt.strip() else DEFAULT_GEMINI_PROMPT
        body = {
            "contents": [
                {
                    "role": "user",
                    "parts": [
                        {"text": request_prompt},
                        {
                            "inlineData": {
                                "mimeType": content_type.split(";", 1)[0].strip() or "audio/webm",
                                "data": base64.b64encode(audio_bytes).decode("ascii"),
                            }
                        },
                    ],
                }
            ]
        }
        candidate_models = [provider.model]
        for fallback in ("gemini-2.5-flash", "gemini-2.0-flash"):
            if fallback not in candidate_models:
                candidate_models.append(fallback)
        used_model = provider.model
        gemini_response: httpx.Response | None = None
        last_status: int | None = None
        try:
            async with httpx.AsyncClient(timeout=60.0) as client:
                for candidate_model in candidate_models:
                    used_model = candidate_model
                    model_path = quote(candidate_model, safe="-_.")
                    attempts = 3 if candidate_model == provider.model else 1
                    for attempt in range(attempts):
                        gemini_response = await client.post(
                            f"{provider.base_url}/models/{model_path}:generateContent",
                            headers={
                                "x-goog-api-key": provider.api_key,
                                "Content-Type": "application/json",
                            },
                            json=body,
                        )
                        if gemini_response.status_code < 400:
                            break
                        if candidate_model == provider.model or gemini_response.status_code != 404:
                            last_status = gemini_response.status_code
                        if (
                            gemini_response.status_code in {429, 500, 502, 503, 504}
                            and attempt + 1 < attempts
                        ):
                            await asyncio.sleep(0.4 * (attempt + 1))
                            continue
                        break
                    if gemini_response is not None and gemini_response.status_code < 400:
                        break
                    if gemini_response is not None and gemini_response.status_code not in {
                        400,
                        404,
                        429,
                        500,
                        502,
                        503,
                        504,
                    }:
                        break
        except httpx.HTTPError as exc:
            raise VoiceError(
                "VOICE_PROVIDER_ERROR",
                "Could not reach the configured speech-to-text provider.",
                status_code=502,
            ) from exc
        if gemini_response is None:
            raise VoiceError(
                "VOICE_PROVIDER_ERROR",
                "Could not reach the configured speech-to-text provider.",
                status_code=502,
            )
        if gemini_response.status_code >= 400:
            reported_status = last_status or gemini_response.status_code
            raise VoiceError(
                "VOICE_PROVIDER_ERROR",
                f"The configured speech-to-text provider returned HTTP {reported_status}.",
                status_code=502,
            )
        try:
            payload = gemini_response.json()
            parts = payload["candidates"][0]["content"]["parts"]
            text = " ".join(
                str(part["text"]).strip()
                for part in parts
                if isinstance(part, dict) and isinstance(part.get("text"), str)
            ).strip()
        except (KeyError, IndexError, TypeError, ValueError) as exc:
            raise VoiceError(
                "VOICE_PROVIDER_INVALID_RESPONSE",
                "The speech-to-text provider returned an unreadable response.",
                status_code=502,
            ) from exc
        return {"text": text, "provider": provider.name, "model": used_model}

    whisper_bin = shutil.which("whisper")
    if whisper_bin:
        text = await asyncio.to_thread(
            _transcribe_with_local_whisper_sync,
            whisper_bin,
            audio_bytes,
            filename,
            language,
        )
        return {
            "text": text,
            "provider": "local_whisper",
            "model": "base",
        }

    raise VoiceError(
        "VOICE_PROVIDER_UNAVAILABLE",
        "No speech-to-text provider is configured. Add an OpenAI or Google provider, set the documented environment variables, or install local Whisper.",
        status_code=503,
    )
