from __future__ import annotations

from pathlib import Path

from app.core.config import Settings
from app.core.errors import ApiError
from app.ingestion.services.extractors.base import (
    BaseExtractor,
    ExtractionRequest,
    ExtractionResult,
)
from app.ingestion.services.processing.audio_transcription import (
    AudioTranscriptionError,
    transcribe_audio_bytes,
)

AUDIO_EXTENSIONS = frozenset(
    {".mp3", ".wav", ".ogg", ".m4a", ".flac", ".webm", ".aac", ".opus", ".wma"}
)


class AudioTranscriptionExtractor(BaseExtractor):
    """Extract spoken text from audio files via OpenAI/Gemini STT or local Whisper."""

    supported_extensions = AUDIO_EXTENSIONS
    extraction_method = "audio_transcription"

    def __init__(
        self,
        *,
        max_text_chars: int = 2_000_000,
        settings: Settings | None = None,
    ) -> None:
        self.max_text_chars = max_text_chars
        self.settings = settings

    def can_handle(self, request: ExtractionRequest) -> bool:
        ext = Path(request.filename).suffix.lower()
        return ext in self.supported_extensions or request.content_type.lower().startswith("audio/")

    def extract(self, request: ExtractionRequest) -> ExtractionResult:
        try:
            result = transcribe_audio_bytes(
                payload=request.payload,
                filename=request.filename,
                content_type=request.content_type or "audio/mpeg",
                settings=self.settings,
            )
        except AudioTranscriptionError as exc:
            mapped_code = (
                "SERVICE_OVERLOAD" if exc.status_code in {502, 503} else "VALIDATION_ERROR"
            )
            raise ApiError(
                code=mapped_code,
                message=exc.message,
                status_code=exc.status_code,
            ) from exc

        transcript = str(result.get("text") or "").strip()[: self.max_text_chars]
        provider = str(result.get("provider") or "whisper")
        model = str(result.get("model") or "whisper")
        formatted = f"# Audio Transcript: {request.filename}\n\n{transcript}\n"
        return ExtractionResult(
            text=formatted,
            extraction_method=self.extraction_method,
            page_count=1,
            coverage_score=1.0 if transcript else 0.0,
            ocr_used=False,
            layout_blocks=[
                {"page": 1, "text": formatted, "stt_provider": provider, "stt_model": model}
            ],
        )
