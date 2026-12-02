"""Local ultra-low-latency streaming speech-to-text powered by ``sherpa-onnx``.

Uses a streaming Zipformer/Transducer ONNX model stored under
``<averqel_home>/models/stt/`` to decode 16 kHz PCM audio frames incrementally
with ~50-150 ms latency per word and zero external audio uploads during
dictation.
"""

from __future__ import annotations

import asyncio
import importlib.util
import os
import tarfile
import tempfile
import threading
from array import array
from pathlib import Path
from typing import Any

import httpx

from app.core.config import Settings, get_settings

SHERPA_MODEL_NAME = "sherpa-onnx-streaming-zipformer-en-2023-06-26"
SHERPA_MODEL_URL = (
    "https://github.com/k2-fsa/sherpa-onnx/releases/download/asr-models/"
    f"{SHERPA_MODEL_NAME}.tar.bz2"
)
_TOKENS_FILE = "tokens.txt"
_ENCODER_FILE = "encoder-epoch-99-avg-1-chunk-16-left-128.int8.onnx"
_DECODER_FILE = "decoder-epoch-99-avg-1-chunk-16-left-128.onnx"
_JOINER_FILE = "joiner-epoch-99-avg-1-chunk-16-left-128.int8.onnx"

_DOWNLOAD_LOCK: asyncio.Lock | None = None
_RECOGNIZER_LOCK = threading.Lock()
_RECOGNIZER_CACHE: dict[str, Any] = {}


class SherpaVoiceError(Exception):
    """Raised when sherpa-onnx setup or streaming fails."""

    def __init__(self, code: str, message: str, *, status_code: int = 500) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.status_code = status_code


def is_sherpa_available() -> bool:
    """Return True when the ``sherpa_onnx`` Python package is installed."""
    return importlib.util.find_spec("sherpa_onnx") is not None


def sherpa_models_root(settings: Settings | None = None) -> Path:
    """Return ``<averqel_home>/models/stt``."""
    resolved = settings or get_settings()
    averqel_home = getattr(resolved, "averqel_home", None) or os.environ.get("AVERQEL_HOME")
    base_home = Path(averqel_home) if averqel_home else (Path.home() / ".averqel-harness")
    return (base_home / "models" / "stt").resolve()


def sherpa_model_dir(settings: Settings | None = None) -> Path:
    """Return the directory for the default streaming Zipformer model."""
    return sherpa_models_root(settings) / SHERPA_MODEL_NAME


def _required_model_paths(model_dir: Path) -> tuple[Path, Path, Path, Path]:
    return (
        model_dir / _TOKENS_FILE,
        model_dir / _ENCODER_FILE,
        model_dir / _DECODER_FILE,
        model_dir / _JOINER_FILE,
    )


def is_sherpa_model_ready(settings: Settings | None = None) -> bool:
    """Return True when all required ONNX files for the streaming model exist on disk."""
    model_dir = sherpa_model_dir(settings)
    return all(path.is_file() for path in _required_model_paths(model_dir))


def _extract_model_archive_sync(archive_path: Path, dest_root: Path) -> None:
    dest_root.mkdir(parents=True, exist_ok=True)
    with tarfile.open(archive_path, mode="r:bz2") as tar:
        for member in tar.getmembers():
            member_path = (dest_root / member.name).resolve()
            if dest_root not in member_path.parents and member_path != dest_root:
                continue
            if member.isdir():
                member_path.mkdir(parents=True, exist_ok=True)
            elif member.isfile():
                member_path.parent.mkdir(parents=True, exist_ok=True)
                extracted = tar.extractfile(member)
                if extracted is not None:
                    with extracted:
                        member_path.write_bytes(extracted.read())


async def ensure_sherpa_model(settings: Settings | None = None) -> Path:
    """Ensure the streaming Zipformer ONNX model is present locally, downloading if needed."""
    if not is_sherpa_available():
        raise SherpaVoiceError(
            "SHERPA_NOT_INSTALLED",
            "sherpa-onnx is not installed in this Python environment.",
            status_code=503,
        )

    model_dir = sherpa_model_dir(settings)
    if is_sherpa_model_ready(settings):
        return model_dir

    global _DOWNLOAD_LOCK
    if _DOWNLOAD_LOCK is None:
        _DOWNLOAD_LOCK = asyncio.Lock()

    async with _DOWNLOAD_LOCK:
        if is_sherpa_model_ready(settings):
            return model_dir

        models_root = sherpa_models_root(settings)
        models_root.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(prefix="sherpa-dl-") as tmp_dir:
            archive_path = Path(tmp_dir) / f"{SHERPA_MODEL_NAME}.tar.bz2"
            try:
                async with httpx.AsyncClient(timeout=300.0, follow_redirects=True) as client:
                    async with client.stream("GET", SHERPA_MODEL_URL) as response:
                        if response.status_code >= 400:
                            raise SherpaVoiceError(
                                "SHERPA_MODEL_DOWNLOAD_FAILED",
                                f"Model download returned HTTP {response.status_code}.",
                                status_code=502,
                            )
                        with archive_path.open("wb") as handle:
                            async for chunk in response.aiter_bytes(chunk_size=65_536):
                                handle.write(chunk)
            except httpx.HTTPError as exc:
                raise SherpaVoiceError(
                    "SHERPA_MODEL_DOWNLOAD_FAILED",
                    f"Failed to download sherpa-onnx streaming model: {exc}",
                    status_code=502,
                ) from exc

            await asyncio.to_thread(_extract_model_archive_sync, archive_path, models_root)

    if not is_sherpa_model_ready(settings):
        raise SherpaVoiceError(
            "SHERPA_MODEL_INCOMPLETE",
            "Downloaded sherpa-onnx archive is missing required ONNX files.",
            status_code=500,
        )
    return model_dir


def get_sherpa_recognizer(settings: Settings | None = None) -> Any:
    """Return a cached ``sherpa_onnx.OnlineRecognizer`` instance."""
    if not is_sherpa_available():
        raise SherpaVoiceError(
            "SHERPA_NOT_INSTALLED",
            "sherpa-onnx is not installed in this Python environment.",
            status_code=503,
        )
    model_dir = sherpa_model_dir(settings)
    if not is_sherpa_model_ready(settings):
        raise SherpaVoiceError(
            "SHERPA_MODEL_MISSING",
            "Local sherpa-onnx streaming model has not been downloaded yet.",
            status_code=503,
        )

    cache_key = str(model_dir)
    with _RECOGNIZER_LOCK:
        cached = _RECOGNIZER_CACHE.get(cache_key)
        if cached is not None:
            return cached

        import sherpa_onnx

        tokens, encoder, decoder, joiner = _required_model_paths(model_dir)
        recognizer = sherpa_onnx.OnlineRecognizer.from_transducer(
            tokens=str(tokens),
            encoder=str(encoder),
            decoder=str(decoder),
            joiner=str(joiner),
            num_threads=2,
            sample_rate=16_000,
            feature_dim=80,
            enable_endpoint_detection=True,
            rule1_min_trailing_silence=2.4,
            rule2_min_trailing_silence=1.2,
            rule3_min_utterance_length=20.0,
            decoding_method="greedy_search",
        )
        _RECOGNIZER_CACHE[cache_key] = recognizer
        return recognizer


class SherpaStreamingSession:
    """Stateful incremental decoder for one live microphone WebSocket session."""

    def __init__(self, recognizer: Any, *, sample_rate: int = 16_000) -> None:
        self._recognizer = recognizer
        self._stream = recognizer.create_stream()
        self._sample_rate = sample_rate
        self._last_text = ""

    def accept_pcm_bytes(
        self,
        raw_bytes: bytes,
        *,
        sample_format: str = "f32le",
    ) -> list[dict[str, str]]:
        """Decode an incoming PCM audio chunk and emit ``partial`` / ``final`` events."""
        if not raw_bytes:
            return []

        if sample_format == "s16le":
            usable = len(raw_bytes) - (len(raw_bytes) % 2)
            if usable <= 0:
                return []
            ints = array("h")
            ints.frombytes(raw_bytes[:usable])
            samples = [float(sample) / 32768.0 for sample in ints]
        else:
            usable = len(raw_bytes) - (len(raw_bytes) % 4)
            if usable <= 0:
                return []
            floats = array("f")
            floats.frombytes(raw_bytes[:usable])
            samples = list(floats)

        if not samples:
            return []

        self._stream.accept_waveform(self._sample_rate, samples)
        while self._recognizer.is_ready(self._stream):
            self._recognizer.decode_stream(self._stream)

        events: list[dict[str, str]] = []
        current_text = str(self._recognizer.get_result(self._stream) or "").strip()
        is_endpoint = bool(self._recognizer.is_endpoint(self._stream))

        if current_text and current_text != self._last_text:
            self._last_text = current_text
            if not is_endpoint:
                events.append({"type": "partial", "text": current_text})

        if is_endpoint:
            if current_text:
                events.append({"type": "final", "text": current_text})
            self._recognizer.reset(self._stream)
            self._last_text = ""

        return events

    def finish(self) -> dict[str, str] | None:
        """Flush any trailing buffered audio and return the final transcript if non-empty."""
        self._stream.input_finished()
        while self._recognizer.is_ready(self._stream):
            self._recognizer.decode_stream(self._stream)
        final_text = str(self._recognizer.get_result(self._stream) or "").strip()
        self._recognizer.reset(self._stream)
        self._last_text = ""
        if final_text:
            return {"type": "final", "text": final_text}
        return None
