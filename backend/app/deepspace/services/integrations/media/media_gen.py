"""Provider-aware image and video generation for DeepSpace.

Built-in adapters use OpenAI's Images/Sora APIs and Google's Gemini
Interactions API. Other configured providers can opt into the documented
OpenAI-compatible image/video protocol through provider metadata.
"""

from __future__ import annotations

import asyncio
import base64
import json
import logging
import math
import os
import re
import tempfile
import uuid
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Literal
from urllib.parse import urlparse

import httpx
from sqlalchemy.orm import Session

from app.core.config import Settings
from app.deepspace.services.workspace.core.workspace_root import resolve_within_root
from app.providers.models.provider_config import ProviderConfig
from app.providers.repositories.provider_configs import ProviderConfigsRepository
from app.providers.services.management.provider_secret_crypto import ProviderSecretCryptoError
from app.providers.services.management.provider_secret_service import ProviderSecretService

logger = logging.getLogger(__name__)

MediaKind = Literal["image", "video"]
OPENAI_DEFAULT_BASE_URL = "https://api.openai.com/v1"
GOOGLE_DEFAULT_BASE_URL = "https://generativelanguage.googleapis.com/v1beta"
DEFAULT_MODELS = {
    "openai": {"image": "gpt-image-2", "video": "sora-2"},
    "google": {"image": "gemini-nano-banana-2.1", "video": "gemini-omni-1.2-flash"},
}
MAX_REFERENCE_BYTES = 20 * 1024 * 1024
MAX_OUTPUT_BYTES = 512 * 1024 * 1024
VIDEO_DEADLINE_SECONDS = 30 * 60
VIDEO_POLL_SECONDS = 5


class MediaGenError(Exception):
    """A safe, user-facing media provider or generation failure."""

    def __init__(self, code: str, message: str, *, status_code: int = 400) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.status_code = status_code


@dataclass(frozen=True, slots=True)
class MediaProvider:
    """One provider configuration the current user may use for media."""

    config_id: str | None
    name: str
    provider_type: str
    protocol: str
    base_url: str
    api_key: str
    image_model: str | None
    video_model: str | None
    priority: int
    image_models: tuple[str, ...] = ()
    video_models: tuple[str, ...] = ()

    def models(self, kind: MediaKind) -> tuple[str, ...]:
        """Return the explicitly configured models for one media kind."""
        configured = self.image_models if kind == "image" else self.video_models
        primary = self.image_model if kind == "image" else self.video_model
        return configured or ((primary,) if primary else ())

    def model(self, kind: MediaKind, requested: str | None) -> str:
        supported = self.models(kind)
        value = requested or (supported[0] if supported else None)
        if not supported:
            raise MediaGenError(
                "MEDIA_MODEL_UNCONFIGURED",
                f"No {kind} model is configured for {self.name}. Choose a provider/model in media settings.",
                status_code=503,
            )
        if value not in supported:
            raise MediaGenError(
                "MEDIA_MODEL_UNAVAILABLE",
                f"The requested {kind} model is not enabled for {self.name}.",
                status_code=503,
            )
        return value


def _configured_provider(
    provider: ProviderConfig,
    api_key: str | None,
) -> MediaProvider | None:
    if not provider.enabled:
        return None
    metadata = dict(provider.metadata_json or {})
    raw_media = metadata.get("media_generation")
    media: dict[str, Any] = raw_media if isinstance(raw_media, dict) else {}
    provider_type = str(provider.provider_type or "").casefold()
    protocol = str(media.get("protocol") or "").casefold()

    # These are provider-specific native APIs; no API compatibility is
    # inferred from a model name or from the provider's chat capability.
    if not protocol and provider_type == "openai":
        protocol = "openai"
    elif not protocol and provider_type == "google":
        protocol = "gemini_interactions"
    if protocol not in {"openai", "gemini_interactions", "openai_compatible"}:
        return None
    if not api_key:
        return None
    defaults = DEFAULT_MODELS.get(provider_type, {})
    raw_models = media.get("models")
    models: dict[str, Any] = raw_models if isinstance(raw_models, dict) else {}

    def configured_models(kind: MediaKind) -> tuple[str, ...]:
        raw = models.get(kind, defaults.get(kind))
        values = raw if isinstance(raw, list) else [raw]
        return tuple(dict.fromkeys(str(value).strip() for value in values if str(value).strip()))

    image_models = configured_models("image")
    video_models = configured_models("video")
    if not media.get("image_enabled", True):
        image_models = ()
    if not media.get("video_enabled", True):
        video_models = ()
    base_url = str(provider.api_base_url or "").strip().rstrip("/")
    if not base_url:
        base_url = (
            GOOGLE_DEFAULT_BASE_URL
            if protocol == "gemini_interactions"
            else OPENAI_DEFAULT_BASE_URL
        )
    return MediaProvider(
        config_id=str(provider.id),
        name=str(provider.display_name or provider.provider_type),
        provider_type=provider_type,
        protocol=protocol,
        base_url=base_url,
        api_key=api_key,
        image_model=image_models[0] if image_models else None,
        video_model=video_models[0] if video_models else None,
        priority=int(provider.priority or 100),
        image_models=image_models,
        video_models=video_models,
    )


def _resolve_providers(
    *,
    db: Session | None,
    tenant_id: uuid.UUID | None,
    user_id: uuid.UUID | None,
) -> list[MediaProvider]:
    providers: list[MediaProvider] = []
    configured_types: set[str] = set()
    if db is not None and tenant_id is not None and user_id is not None:
        configs = ProviderConfigsRepository(db).list_by_tenant(
            tenant_id=tenant_id,
            owner_user_id=user_id,
        )
        configured_types = {str(item.provider_type).casefold() for item in configs}
        secrets = ProviderSecretService(db)
        for config in configs:
            try:
                api_key = (
                    None
                    if config.auth_mode in {"none", "local_no_key"}
                    else secrets.get_secret_value(
                        tenant_id=tenant_id,
                        provider_config_id=config.id,
                        secret_type="api_key",
                    )
                )
            except ProviderSecretCryptoError:
                api_key = None
            resolved = _configured_provider(config, api_key)
            if resolved is not None:
                providers.append(resolved)

    # Keep environment-based setup useful for a standalone desktop or local
    # install that has not created provider records yet. Never expose values.
    for provider_type, protocol, env_name in (
        ("openai", "openai", "OPENAI_API_KEY"),
        ("google", "gemini_interactions", "GEMINI_API_KEY"),
    ):
        api_key = os.environ.get(env_name, "").strip()
        if api_key and provider_type not in configured_types:
            base_url = (
                os.environ.get("GEMINI_API_BASE_URL", "").strip().rstrip("/")
                if provider_type == "google"
                else os.environ.get("OPENAI_BASE_URL", "").strip().rstrip("/")
            )
            providers.append(
                MediaProvider(
                    config_id=None,
                    name=provider_type,
                    provider_type=provider_type,
                    protocol=protocol,
                    base_url=base_url
                    or (
                        GOOGLE_DEFAULT_BASE_URL
                        if provider_type == "google"
                        else OPENAI_DEFAULT_BASE_URL
                    ),
                    api_key=api_key,
                    image_model=DEFAULT_MODELS[provider_type]["image"],
                    video_model=DEFAULT_MODELS[provider_type]["video"],
                    priority=1000,
                    image_models=(DEFAULT_MODELS[provider_type]["image"],),
                    video_models=(DEFAULT_MODELS[provider_type]["video"],),
                )
            )
    return sorted(providers, key=lambda item: (item.priority, item.name.casefold()))


def _select_provider(
    *,
    providers: list[MediaProvider],
    kind: MediaKind,
    provider_config_id: str | None,
    model: str | None,
) -> tuple[MediaProvider, str]:
    requested_id = str(provider_config_id or "").strip()
    requested_model = str(model or "").strip()
    candidates = [item for item in providers if item.models(kind)]
    if requested_id:
        candidates = [item for item in candidates if item.config_id == requested_id]
    if requested_model:
        candidates = [item for item in candidates if requested_model in item.models(kind)]
    if not candidates:
        raise MediaGenError(
            "MEDIA_PROVIDER_UNAVAILABLE",
            f"No configured provider can generate {kind} media with the requested provider/model.",
            status_code=503,
        )
    if not requested_id and requested_model and len(candidates) > 1:
        raise MediaGenError(
            "MEDIA_PROVIDER_AMBIGUOUS",
            "More than one configured provider has this model name. Specify provider_config_id.",
        )
    selected = candidates[0]
    return selected, selected.model(kind, requested_model or None)


def get_media_generation_status(
    settings: Settings | None = None,
    *,
    db: Session | None = None,
    tenant_id: uuid.UUID | None = None,
    user_id: uuid.UUID | None = None,
) -> dict[str, Any]:
    """Return configured model choices without making billable provider calls."""
    del settings  # Provider credentials are resolved from scoped saved config or local env.
    providers = _resolve_providers(db=db, tenant_id=tenant_id, user_id=user_id)
    items = [
        {
            "provider_config_id": provider.config_id,
            "provider": provider.name,
            "provider_type": provider.provider_type,
            "protocol": provider.protocol,
            "image_model": provider.image_model,
            "video_model": provider.video_model,
            "image_models": list(provider.models("image")),
            "video_models": list(provider.models("video")),
        }
        for provider in providers
    ]
    return {
        "image_available": any(item["image_models"] for item in items),
        "video_available": any(item["video_models"] for item in items),
        "image_configured": any(item["image_models"] for item in items),
        "video_configured": any(item["video_models"] for item in items),
        "providers": items,
        "live_tested": False,
    }


def _output_path(
    root: Path, requested: str | None, extension: str, prefix: str
) -> tuple[Path, str]:
    if requested and requested.strip():
        target = resolve_within_root(root, requested.strip()).absolute
        allowed_extensions = (
            {".mp4"} if extension == ".mp4" else {".png", ".jpg", ".jpeg", ".webp", ".gif"}
        )
        if target.suffix.lower() not in allowed_extensions:
            expected = "MP4" if extension == ".mp4" else "image"
            raise MediaGenError(
                "MEDIA_PATH_INVALID", f"Choose a supported {expected} file extension."
            )
    else:
        target = resolve_within_root(
            root, f".deepspace/generated/{prefix}-{uuid.uuid4().hex[:12]}{extension}"
        ).absolute
    target.parent.mkdir(parents=True, exist_ok=True)
    return target, target.relative_to(root.resolve()).as_posix()


def _image_mime(data: bytes) -> str | None:
    if data.startswith(b"\x89PNG\r\n\x1a\n"):
        return "image/png"
    if data.startswith(b"\xff\xd8\xff"):
        return "image/jpeg"
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "image/webp"
    if data[:6] in {b"GIF87a", b"GIF89a"}:
        return "image/gif"
    return None


def _atomic_write(path: Path, data: bytes) -> None:
    if not data or len(data) > MAX_OUTPUT_BYTES:
        raise MediaGenError(
            "MEDIA_OUTPUT_INVALID",
            "The provider returned an empty or oversized file.",
            status_code=502,
        )
    temp_name: str | None = None
    try:
        with tempfile.NamedTemporaryFile(
            dir=path.parent, prefix=f".{path.name}.", delete=False
        ) as handle:
            temp_name = handle.name
            handle.write(data)
            handle.flush()
            os.fsync(handle.fileno())
        Path(temp_name).replace(path)
    finally:
        if temp_name and Path(temp_name).exists():
            Path(temp_name).unlink(missing_ok=True)


def _headers(provider: MediaProvider) -> dict[str, str]:
    if provider.protocol == "gemini_interactions":
        return {"x-goog-api-key": provider.api_key, "Content-Type": "application/json"}
    return {"Authorization": f"Bearer {provider.api_key}", "Content-Type": "application/json"}


def _error_from_response(kind: MediaKind, response: httpx.Response) -> MediaGenError:
    # Do not echo provider response bodies: they can contain identifiers,
    # request data, or sensitive implementation details.
    labels = {"image": "Image", "video": "Video"}
    return MediaGenError(
        f"{kind.upper()}_PROVIDER_ERROR",
        f"{labels[kind]} provider returned HTTP {response.status_code}.",
        status_code=502,
    )


def _json(response: httpx.Response, kind: MediaKind) -> dict[str, Any]:
    try:
        body = response.json()
    except (ValueError, json.JSONDecodeError) as exc:
        raise MediaGenError(
            f"{kind.upper()}_INVALID_RESPONSE", "Provider returned invalid JSON.", status_code=502
        ) from exc
    if not isinstance(body, dict):
        raise MediaGenError(
            f"{kind.upper()}_INVALID_RESPONSE",
            "Provider returned an invalid response.",
            status_code=502,
        )
    return body


async def _read_references(root: Path, references: list[str] | None) -> list[dict[str, str]]:
    result: list[dict[str, str]] = []
    for raw_path in references or []:
        if re.match(r"^https?://", raw_path.strip(), re.I):
            raise MediaGenError(
                "MEDIA_REFERENCE_UNSUPPORTED",
                "Use image files inside this workspace as references; remote URLs are not fetched by the media service.",
            )
        target = resolve_within_root(root, raw_path).absolute
        try:
            if target.stat().st_size > MAX_REFERENCE_BYTES:
                raise MediaGenError(
                    "MEDIA_REFERENCE_TOO_LARGE",
                    f"Reference image exceeds {MAX_REFERENCE_BYTES // (1024 * 1024)} MiB.",
                )
            data = await asyncio.to_thread(target.read_bytes)
        except MediaGenError:
            raise
        except OSError as exc:
            raise MediaGenError(
                "MEDIA_REFERENCE_UNREADABLE", f"Could not read reference image: {raw_path}."
            ) from exc
        if len(data) > MAX_REFERENCE_BYTES:
            raise MediaGenError(
                "MEDIA_REFERENCE_TOO_LARGE",
                f"Reference image exceeds {MAX_REFERENCE_BYTES // (1024 * 1024)} MiB.",
            )
        mime = _image_mime(data)
        if mime is None:
            raise MediaGenError(
                "MEDIA_REFERENCE_INVALID", f"Reference is not a supported image: {raw_path}."
            )
        result.append({"data": base64.b64encode(data).decode("ascii"), "mime_type": mime})
    return result


async def _openai_image(
    client: httpx.AsyncClient,
    provider: MediaProvider,
    model: str,
    prompt: str,
    size: str,
    references: list[dict[str, str]],
) -> bytes:
    headers = _headers(provider)
    if references:
        files = [
            (
                "image[]",
                (
                    f"reference-{index}.{ref['mime_type'].split('/')[-1]}",
                    base64.b64decode(ref["data"]),
                    ref["mime_type"],
                ),
            )
            for index, ref in enumerate(references)
        ]
        data = {"model": model, "prompt": prompt, "size": size, "n": "1"}
        response = await client.post(
            f"{provider.base_url}/images/edits",
            headers={"Authorization": headers["Authorization"]},
            data=data,
            files=files,
        )
    else:
        response = await client.post(
            f"{provider.base_url}/images/generations",
            headers=headers,
            json={"model": model, "prompt": prompt, "size": size, "n": 1, "output_format": "png"},
        )
    if response.is_error:
        raise _error_from_response("image", response)
    body = _json(response, "image")
    rows = body.get("data")
    first = rows[0] if isinstance(rows, list) and rows else {}
    encoded = first.get("b64_json") if isinstance(first, dict) else None
    if not isinstance(encoded, str) or not encoded:
        raise MediaGenError(
            "IMAGE_EMPTY_RESPONSE", "Image provider returned no image data.", status_code=502
        )
    try:
        return base64.b64decode(encoded, validate=True)
    except ValueError as exc:
        raise MediaGenError(
            "IMAGE_INVALID_RESPONSE", "Image provider returned invalid image data.", status_code=502
        ) from exc


async def _gemini_image(
    client: httpx.AsyncClient,
    provider: MediaProvider,
    model: str,
    prompt: str,
    size: str,
    references: list[dict[str, str]],
) -> bytes:
    match = re.fullmatch(r"\s*(\d{2,4})x(\d{2,4})\s*", size, re.IGNORECASE)
    if not match:
        raise MediaGenError("IMAGE_SIZE_INVALID", "Choose image dimensions in WIDTHxHEIGHT format.")
    width, height = (int(value) for value in match.groups())
    if width <= 0 or height <= 0 or max(width, height) > 4096:
        raise MediaGenError(
            "IMAGE_SIZE_INVALID", "Gemini image dimensions must be between 1 and 4096 pixels."
        )
    divisor = math.gcd(width, height)
    aspect = f"{width // divisor}:{height // divisor}"
    supported_aspects = {
        "1:1",
        "3:2",
        "2:3",
        "3:4",
        "4:3",
        "4:5",
        "5:4",
        "9:16",
        "16:9",
        "21:9",
    }
    if aspect not in supported_aspects:
        raise MediaGenError(
            "IMAGE_ASPECT_UNSUPPORTED",
            f"Gemini image generation does not support the {aspect} aspect ratio.",
        )
    longest_edge = max(width, height)
    image_size = "1K" if longest_edge <= 1024 else "2K" if longest_edge <= 2048 else "4K"
    contents: list[dict[str, Any]] = [{"type": "text", "text": prompt}]
    contents.extend({"type": "image", **ref} for ref in references)
    response = await client.post(
        f"{provider.base_url}/interactions",
        headers=_headers(provider),
        json={
            "model": model,
            "input": contents if references else prompt,
            "response_format": {
                "type": "image",
                "aspect_ratio": aspect,
                "image_size": image_size,
            },
            "store": False,
        },
    )
    if response.is_error:
        raise _error_from_response("image", response)
    body = _json(response, "image")
    image = body.get("output_image")
    encoded = image.get("data") if isinstance(image, dict) else None
    if not isinstance(encoded, str) or not encoded:
        encoded = _find_media_data(body, "image")
    if not encoded:
        raise MediaGenError(
            "IMAGE_EMPTY_RESPONSE", "Gemini returned no generated image.", status_code=502
        )
    try:
        return base64.b64decode(encoded, validate=True)
    except ValueError as exc:
        raise MediaGenError(
            "IMAGE_INVALID_RESPONSE", "Gemini returned invalid image data.", status_code=502
        ) from exc


def _find_media_data(value: Any, kind: str) -> str | None:
    if isinstance(value, dict):
        data = value.get("data")
        if value.get("type") == kind and isinstance(data, str):
            return data
        for child in value.values():
            found = _find_media_data(child, kind)
            if found:
                return found
    elif isinstance(value, list):
        for child in value:
            found = _find_media_data(child, kind)
            if found:
                return found
    return None


async def generate_image(
    prompt: str,
    *,
    workspace_root: Path,
    images: list[str] | None = None,
    model: str | None = None,
    provider_config_id: str | None = None,
    path: str | None = None,
    size: str = "1024x1024",
    settings: Settings | None = None,
    db: Session | None = None,
    tenant_id: uuid.UUID | None = None,
    user_id: uuid.UUID | None = None,
) -> dict[str, Any]:
    """Generate an image through the selected configured provider."""
    del settings
    cleaned = prompt.strip()
    if not cleaned:
        raise MediaGenError("MEDIA_EMPTY_PROMPT", "Prompt is required for image generation.")
    providers = _resolve_providers(db=db, tenant_id=tenant_id, user_id=user_id)
    provider, selected_model = _select_provider(
        providers=providers, kind="image", provider_config_id=provider_config_id, model=model
    )
    target, relative = _output_path(workspace_root, path, ".png", "image")
    references = await _read_references(workspace_root, images)
    try:
        async with httpx.AsyncClient(timeout=httpx.Timeout(180.0)) as client:
            if provider.protocol in {"openai", "openai_compatible"}:
                output = await _openai_image(
                    client, provider, selected_model, cleaned, size, references
                )
            else:
                output = await _gemini_image(
                    client, provider, selected_model, cleaned, size, references
                )
    except httpx.HTTPError as exc:
        raise MediaGenError(
            "IMAGE_PROVIDER_ERROR",
            "Image provider request failed. Check provider configuration and retry.",
            status_code=502,
        ) from exc
    mime = _image_mime(output)
    if mime is None:
        raise MediaGenError(
            "IMAGE_INVALID_RESPONSE", "Provider output is not a supported image.", status_code=502
        )
    extension = {
        "image/png": ".png",
        "image/jpeg": ".jpg",
        "image/webp": ".webp",
        "image/gif": ".gif",
    }[mime]
    if target.suffix.lower() != extension:
        target = target.with_suffix(extension)
        relative = target.relative_to(workspace_root.resolve()).as_posix()
    await asyncio.to_thread(_atomic_write, target, output)
    return {
        "status": "ok",
        "id": str(uuid.uuid4()),
        "path": relative,
        "absolute_path": str(target),
        "media_type": mime,
        "size_bytes": len(output),
        "model": selected_model,
        "provider": provider.name,
        "provider_config_id": provider.config_id,
    }


async def _openai_video(
    client: httpx.AsyncClient,
    provider: MediaProvider,
    model: str,
    prompt: str,
    duration: int | None,
    aspect: str | None,
    resolution: str | None,
    references: list[dict[str, str]],
) -> bytes:
    sizes = {"16:9": "1280x720", "9:16": "720x1280", "1:1": "1024x1024"}
    size = sizes.get(aspect or "16:9", "1280x720")
    if resolution:
        numeric = re.search(r"(\d{3,4})", resolution)
        if numeric and int(numeric.group(1)) >= 1080:
            size = {"16:9": "1792x1024", "9:16": "1024x1792", "1:1": "1024x1024"}.get(
                aspect or "16:9", size
            )
    payload: dict[str, Any] = {"model": model, "prompt": prompt, "size": size}
    if duration is not None:
        payload["seconds"] = str(duration)
    if len(references) > 1:
        raise MediaGenError(
            "VIDEO_REFERENCE_UNSUPPORTED",
            "This provider accepts one opening-frame image. Choose a provider/model that supports multiple references.",
        )
    if references:
        image = references[0]
        extension = image["mime_type"].split("/")[-1]
        response = await client.post(
            f"{provider.base_url}/videos",
            headers={"Authorization": f"Bearer {provider.api_key}"},
            data=payload,
            files={
                "input_reference": (
                    f"reference.{extension}",
                    base64.b64decode(image["data"]),
                    image["mime_type"],
                )
            },
        )
    else:
        response = await client.post(
            f"{provider.base_url}/videos", headers=_headers(provider), json=payload
        )
    if response.is_error:
        raise _error_from_response("video", response)
    body = _json(response, "video")
    video_id = body.get("id")
    state = body.get("status")
    if not isinstance(video_id, str) or not video_id:
        encoded = _find_media_data(body, "video")
        if encoded:
            return base64.b64decode(encoded, validate=True)
        raise MediaGenError(
            "VIDEO_INVALID_RESPONSE", "Video provider returned no job identifier.", status_code=502
        )
    try:
        deadline = asyncio.get_running_loop().time() + VIDEO_DEADLINE_SECONDS
        while state in {"queued", "in_progress", "processing", "pending"}:
            if asyncio.get_running_loop().time() >= deadline:
                raise MediaGenError(
                    "VIDEO_TIMEOUT",
                    "Video generation timed out while the provider job was running.",
                    status_code=504,
                )
            await asyncio.sleep(VIDEO_POLL_SECONDS)
            status_response = await client.get(
                f"{provider.base_url}/videos/{video_id}", headers=_headers(provider)
            )
            if status_response.is_error:
                raise _error_from_response("video", status_response)
            body = _json(status_response, "video")
            state = body.get("status")
        if state != "completed":
            raise MediaGenError(
                "VIDEO_PROVIDER_FAILED",
                "Video provider reported that generation failed.",
                status_code=502,
            )
        content = await client.get(
            f"{provider.base_url}/videos/{video_id}/content", headers=_headers(provider)
        )
        if content.is_error:
            raise _error_from_response("video", content)
        if len(content.content) > MAX_OUTPUT_BYTES:
            raise MediaGenError(
                "MEDIA_OUTPUT_INVALID", "Provider returned an oversized video.", status_code=502
            )
        return bytes(content.content)
    finally:
        try:
            cleanup = await client.delete(
                f"{provider.base_url}/videos/{video_id}", headers=_headers(provider)
            )
            if cleanup.is_error:
                logger.warning("OpenAI media video cleanup failed (HTTP %s)", cleanup.status_code)
        except httpx.HTTPError:
            logger.warning("OpenAI media video cleanup request failed")


async def _download_gemini_video_uri(
    client: httpx.AsyncClient,
    provider: MediaProvider,
    uri: str,
) -> bytes:
    """Wait for a Gemini Files API video and download it within the size cap."""
    parsed = urlparse(uri)
    file_match = re.search(r"(?:^|/)files/([A-Za-z0-9_-]+)(?:$|:|\?)", parsed.path)
    if (
        parsed.scheme != "https"
        or parsed.hostname != "generativelanguage.googleapis.com"
        or file_match is None
    ):
        raise MediaGenError(
            "VIDEO_INVALID_RESPONSE",
            "Gemini returned an untrusted video download URL.",
            status_code=502,
        )
    file_id = file_match.group(1)
    deadline = asyncio.get_running_loop().time() + VIDEO_DEADLINE_SECONDS
    while True:
        status_response = await client.get(
            f"{provider.base_url}/files/{file_id}", headers=_headers(provider)
        )
        if status_response.is_error:
            raise _error_from_response("video", status_response)
        file_info = _json(status_response, "video")
        state = str(file_info.get("state") or "").upper()
        if state == "ACTIVE":
            break
        if state == "FAILED":
            raise MediaGenError(
                "VIDEO_PROVIDER_FAILED",
                "Gemini could not prepare the generated video for download.",
                status_code=502,
            )
        if asyncio.get_running_loop().time() >= deadline:
            raise MediaGenError(
                "VIDEO_TIMEOUT",
                "Gemini video file was not ready before the generation deadline.",
                status_code=504,
            )
        await asyncio.sleep(VIDEO_POLL_SECONDS)

    download = await client.get(
        f"{provider.base_url}/files/{file_id}:download?alt=media",
        headers=_headers(provider),
    )
    if download.is_error:
        raise _error_from_response("video", download)
    if len(download.content) > MAX_OUTPUT_BYTES:
        raise MediaGenError(
            "MEDIA_OUTPUT_INVALID", "Provider returned an oversized video.", status_code=502
        )
    return bytes(download.content)


async def _gemini_video(
    client: httpx.AsyncClient,
    provider: MediaProvider,
    model: str,
    prompt: str,
    duration: int | None,
    aspect: str | None,
    resolution: str | None,
    references: list[dict[str, str]],
) -> bytes:
    content: list[dict[str, Any]] = []
    content.extend({"type": "image", **ref} for ref in references)
    content.append({"type": "text", "text": prompt})
    seconds = f"{duration or 5}s"
    payload: dict[str, Any] = {
        "model": model,
        "input": content,
        "response_format": {
            "type": "video",
            "delivery": "uri",
            "duration": seconds,
            "aspect_ratio": aspect or "16:9",
            "resolution": resolution or "720p",
        },
        "background": False,
        "store": True,
    }
    if references:
        payload["generation_config"] = {"video_config": {"task": "image_to_video"}}
    response = await client.post(
        f"{provider.base_url}/interactions", headers=_headers(provider), json=payload
    )
    if response.is_error:
        raise _error_from_response("video", response)
    body = _json(response, "video")
    interaction_id = body.get("id")
    initial_output = body.get("output_video")
    output_uri = (
        initial_output.get("uri") if isinstance(initial_output, dict) else None
    ) or _find_media_uri(body, "video")
    try:
        status = body.get("status")
        deadline = asyncio.get_running_loop().time() + VIDEO_DEADLINE_SECONDS
        while status in {"queued", "in_progress", "processing", "pending"}:
            if not isinstance(interaction_id, str) or not interaction_id:
                raise MediaGenError(
                    "VIDEO_INVALID_RESPONSE",
                    "Gemini returned a running job without an ID.",
                    status_code=502,
                )
            if asyncio.get_running_loop().time() >= deadline:
                raise MediaGenError(
                    "VIDEO_TIMEOUT",
                    "Video generation timed out while the provider job was running.",
                    status_code=504,
                )
            await asyncio.sleep(VIDEO_POLL_SECONDS)
            status_response = await client.get(
                f"{provider.base_url}/interactions/{interaction_id}", headers=_headers(provider)
            )
            if status_response.is_error:
                raise _error_from_response("video", status_response)
            body = _json(status_response, "video")
            status = body.get("status")
            output_video = body.get("output_video")
            output_uri = (
                output_uri
                or (output_video.get("uri") if isinstance(output_video, dict) else None)
                or _find_media_uri(body, "video")
            )
        if status not in {None, "completed", "succeeded"}:
            raise MediaGenError(
                "VIDEO_PROVIDER_FAILED",
                "Gemini reported that video generation failed.",
                status_code=502,
            )
        output_video = body.get("output_video")
        encoded = output_video.get("data") if isinstance(output_video, dict) else None
        encoded = encoded or _find_media_data(body, "video")
        if encoded:
            try:
                return base64.b64decode(encoded, validate=True)
            except ValueError as exc:
                raise MediaGenError(
                    "VIDEO_INVALID_RESPONSE", "Gemini returned invalid video data.", status_code=502
                ) from exc
        if output_uri:
            return await _download_gemini_video_uri(client, provider, output_uri)
        raise MediaGenError(
            "VIDEO_EMPTY_RESPONSE", "Gemini returned no generated video data.", status_code=502
        )
    finally:
        if isinstance(interaction_id, str) and interaction_id:
            try:
                cleanup = await client.delete(
                    f"{provider.base_url}/interactions/{interaction_id}", headers=_headers(provider)
                )
                if cleanup.is_error:
                    logger.warning(
                        "Gemini media interaction cleanup failed (HTTP %s)",
                        cleanup.status_code,
                    )
            except httpx.HTTPError:
                logger.warning("Gemini media interaction cleanup request failed")


def _find_media_uri(value: Any, kind: str) -> str | None:
    if isinstance(value, dict):
        if value.get("type") == kind:
            for key in ("uri", "url"):
                item = value.get(key)
                if isinstance(item, str):
                    return item
        for child in value.values():
            result = _find_media_uri(child, kind)
            if result:
                return result
    elif isinstance(value, list):
        for child in value:
            result = _find_media_uri(child, kind)
            if result:
                return result
    return None


async def generate_video(
    prompt: str,
    *,
    workspace_root: Path,
    start: str | None = None,
    end: str | None = None,
    references: list[str] | None = None,
    duration: int | None = None,
    aspect: str | None = None,
    resolution: str | None = None,
    sound: bool | None = None,
    model: str | None = None,
    provider_config_id: str | None = None,
    path: str | None = None,
    settings: Settings | None = None,
    db: Session | None = None,
    tenant_id: uuid.UUID | None = None,
    user_id: uuid.UUID | None = None,
) -> dict[str, Any]:
    """Generate a video, wait for its provider job, and save it atomically."""
    del settings
    cleaned = prompt.strip()
    if not cleaned:
        raise MediaGenError("MEDIA_EMPTY_PROMPT", "Prompt is required for video generation.")
    if sound is False:
        raise MediaGenError(
            "VIDEO_OPTION_UNSUPPORTED",
            "The selected provider adapter cannot guarantee silent video output. Remove the sound=false option or configure a provider that supports it.",
        )
    providers = _resolve_providers(db=db, tenant_id=tenant_id, user_id=user_id)
    provider, selected_model = _select_provider(
        providers=providers, kind="video", provider_config_id=provider_config_id, model=model
    )
    if duration is not None:
        if provider.protocol == "gemini_interactions" and not 3 <= duration <= 15:
            raise MediaGenError(
                "VIDEO_DURATION_UNSUPPORTED",
                "Gemini video generation supports durations from 3 to 15 seconds.",
            )
        if provider.protocol in {"openai", "openai_compatible"} and duration not in {
            4,
            8,
            12,
            16,
            20,
        }:
            raise MediaGenError(
                "VIDEO_DURATION_UNSUPPORTED",
                "This OpenAI-compatible video API supports durations of 4, 8, 12, 16, or 20 seconds.",
            )
    target, relative = _output_path(workspace_root, path, ".mp4", "video")
    if end and provider.protocol in {"openai", "openai_compatible"}:
        raise MediaGenError(
            "VIDEO_END_FRAME_UNSUPPORTED",
            "The selected OpenAI-compatible video API accepts an opening frame but not an explicit ending frame.",
        )
    frame_refs = [value for value in (start, end) if value]
    media_refs = await _read_references(workspace_root, [*frame_refs, *(references or [])])
    if provider.protocol == "gemini_interactions" and len(media_refs) > 6:
        raise MediaGenError(
            "VIDEO_REFERENCE_LIMIT",
            "Gemini video generation supports up to six reference images.",
        )
    try:
        async with httpx.AsyncClient(
            timeout=httpx.Timeout(90.0, read=VIDEO_DEADLINE_SECONDS)
        ) as client:
            if provider.protocol in {"openai", "openai_compatible"}:
                output = await _openai_video(
                    client,
                    provider,
                    selected_model,
                    cleaned,
                    duration,
                    aspect,
                    resolution,
                    media_refs[:1],
                )
            else:
                output = await _gemini_video(
                    client,
                    provider,
                    selected_model,
                    cleaned,
                    duration,
                    aspect,
                    resolution,
                    media_refs,
                )
    except httpx.HTTPError as exc:
        raise MediaGenError(
            "VIDEO_PROVIDER_ERROR",
            "Video provider request failed. Check provider configuration and retry.",
            status_code=502,
        ) from exc
    if not output.startswith(b"\x00\x00\x00") and not output.startswith(b"RIFF"):
        raise MediaGenError(
            "VIDEO_INVALID_RESPONSE",
            "Provider output does not appear to be a supported video file.",
            status_code=502,
        )
    await asyncio.to_thread(_atomic_write, target, output)
    return {
        "status": "ok",
        "id": str(uuid.uuid4()),
        "path": relative,
        "absolute_path": str(target),
        "media_type": "video/mp4",
        "size_bytes": len(output),
        "model": selected_model,
        "provider": provider.name,
        "provider_config_id": provider.config_id,
    }


__all__ = [
    "MediaGenError",
    "MediaProvider",
    "generate_image",
    "generate_video",
    "get_media_generation_status",
]
