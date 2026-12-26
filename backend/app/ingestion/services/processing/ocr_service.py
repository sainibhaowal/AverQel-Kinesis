from __future__ import annotations

import json
import statistics
import threading
import time
from collections.abc import Mapping
from dataclasses import dataclass, field
from io import BytesIO
from typing import Any

from app.core.averqel_home import averqel_ocr_models_path
from app.core.config import Settings
from app.core.errors import ApiError
from app.ingestion.services.pipeline.parser_service import sanitize_document_text
from app.system.services.metrics_service import observe_extraction_stage

_OCR_MODEL_SETUP_LOCK = threading.Lock()


@dataclass(slots=True)
class OcrResult:
    text: str
    confidence: float
    warnings: list[str] = field(default_factory=list)
    engine: str = ""


@dataclass(slots=True)
class OcrPageResult:
    page_number: int
    text: str
    confidence: float
    warnings: list[str] = field(default_factory=list)


class OcrService:
    def __init__(self, settings: Settings) -> None:
        self.settings = settings
        self._rapidocr: Any | None = None
        self._rapidocr_lock = threading.Lock()

    def extract_image_text(self, payload: bytes, filename: str) -> OcrResult:
        with observe_extraction_stage("ocr"):
            if not self.settings.ocr_enabled:
                raise ApiError(
                    code="OCR_UNAVAILABLE",
                    message="OCR is disabled in service settings.",
                    status_code=503,
                )

            if self.settings.ocr_engine in {"paddleocr", "rapidocr"}:
                return self._extract_with_rapidocr(payload=payload, filename=filename)

            raise ApiError(
                code="OCR_UNAVAILABLE",
                message="Configured OCR engine is not available.",
                status_code=503,
                details={"engine": self.settings.ocr_engine},
            )

    def extract_pdf_page_text(
        self, images: list[bytes], page_numbers: list[int] | None = None
    ) -> list[OcrPageResult]:
        if len(images) > self.settings.ocr_max_pages:
            raise ApiError(
                code="OCR_PAGE_LIMIT_EXCEEDED",
                message="OCR page processing limit exceeded.",
                status_code=422,
                details={"max_pages": self.settings.ocr_max_pages},
            )

        results: list[OcrPageResult] = []
        indices = page_numbers or [index + 1 for index in range(len(images))]
        for page_number, image_payload in zip(indices, images, strict=True):
            page_result = self.extract_image_text(image_payload, filename=f"page-{page_number}.png")
            page_warnings = [
                f"ocr_page_{page_number}_{warning}" for warning in page_result.warnings
            ]
            results.append(
                OcrPageResult(
                    page_number=page_number,
                    text=page_result.text,
                    confidence=page_result.confidence,
                    warnings=page_warnings,
                )
            )
        return results

    def _extract_with_rapidocr(self, *, payload: bytes, filename: str) -> OcrResult:
        image = self._load_image(payload=payload)
        self._guard_dimensions(image.width, image.height)

        try:
            import numpy as np
            from rapidocr import RapidOCR
        except Exception as exc:  # noqa: BLE001
            raise ApiError(
                code="OCR_UNAVAILABLE",
                message="RapidOCR (ONNX Runtime CPU) is required for OCR extraction.",
                status_code=503,
            ) from exc

        attempts = max(self.settings.ocr_retry_attempts, 1)
        last_error: Exception | None = None

        for attempt in range(1, attempts + 1):
            try:
                ocr = self._get_rapidocr(RapidOCR)
                started = time.perf_counter()
                image_array = np.asarray(image.convert("RGB"))
                from app.local_vector.onnx_runtime import is_ppocrv5_model_ready

                if is_ppocrv5_model_ready(averqel_ocr_models_path()):
                    raw_output = ocr(image_array, use_det=True, use_cls=False, use_rec=True)
                else:
                    # Several ingestion jobs can reach OCR before first-use
                    # model downloads finish. Serialize only that first load.
                    with _OCR_MODEL_SETUP_LOCK:
                        raw_output = ocr(image_array, use_det=True, use_cls=False, use_rec=True)
                result = self._rapidocr_lines(raw_output)
                elapsed = time.perf_counter() - started
                if elapsed > self.settings.ocr_timeout_seconds:
                    raise ApiError(
                        code="OCR_TIMEOUT",
                        message="OCR processing timed out.",
                        status_code=504,
                        details={
                            "timeout_seconds": self.settings.ocr_timeout_seconds,
                            "elapsed_seconds": round(elapsed, 3),
                        },
                    )

                texts, confidence_values = self._extract_rapidocr_result(result)
                text = sanitize_document_text(" ".join(texts)).strip()
                confidence = statistics.fmean(confidence_values) if confidence_values else 0.0
                warnings: list[str] = []
                if confidence < self.settings.ocr_min_confidence:
                    warnings.append("ocr_low_confidence")
                if not text:
                    warnings.append("ocr_no_text_extracted")
                return OcrResult(
                    text=text,
                    confidence=round(min(max(confidence, 0.0), 1.0), 4),
                    warnings=warnings,
                    engine="rapidocr",
                )
            except ApiError:
                raise
            except Exception as exc:  # noqa: BLE001
                last_error = exc

            if attempt < attempts:
                time.sleep(min(0.25 * attempt, 1.0))

        raise ApiError(
            code="OCR_FAILED",
            message="RapidOCR extraction failed.",
            status_code=422,
            details={"filename": filename},
        ) from last_error

    def _get_rapidocr(self, rapid_ocr_class: Any) -> Any:
        if self._rapidocr is not None:
            return self._rapidocr

        with self._rapidocr_lock:
            if self._rapidocr is not None:
                return self._rapidocr

            from rapidocr import EngineType, LangDet, ModelType, OCRVersion

            language = self._rapidocr_language(self.settings.ocr_languages) or "en"
            model_root = averqel_ocr_models_path()
            # RapidOCR 3.x defaults to PP-OCRv6; pin every stage to PP-OCRv5
            # and ONNX Runtime. No CUDA, Paddle, or Torch backend is selected.
            self._rapidocr = rapid_ocr_class(
                params={
                    "Global.model_root_dir": str(model_root),
                    "Det.engine_type": EngineType.ONNXRUNTIME,
                    "Det.lang_type": LangDet.MULTI,
                    "Det.model_type": ModelType.MOBILE,
                    "Det.ocr_version": OCRVersion.PPOCRV5,
                    "Rec.engine_type": EngineType.ONNXRUNTIME,
                    "Rec.lang_type": language,
                    "Rec.model_type": ModelType.MOBILE,
                    "Rec.ocr_version": OCRVersion.PPOCRV5,
                    "Cls.engine_type": EngineType.ONNXRUNTIME,
                    "Cls.ocr_version": OCRVersion.PPOCRV5,
                }
            )
            return self._rapidocr

    @staticmethod
    def _rapidocr_lines(result: Any) -> list[Any]:
        """Normalize RapidOCR 3.x results and the legacy ONNX tuple format."""
        if result is None:
            return []
        if isinstance(result, tuple):
            return result[0] if result and isinstance(result[0], list) else []
        texts = getattr(result, "txts", None)
        if isinstance(texts, list | tuple):
            scores = getattr(result, "scores", [])
            boxes = getattr(result, "boxes", [])
            return [
                [
                    boxes[index] if index < len(boxes) else [],
                    text,
                    scores[index] if index < len(scores) else 0.0,
                ]
                for index, text in enumerate(texts)
            ]
        return result if isinstance(result, list) else []

    @staticmethod
    def _rapidocr_language(languages: list[str]) -> str | None:
        if not languages:
            return None
        aliases = {
            "eng": "en",
            "en": "en",
            "deu": "german",
            "de": "german",
            "fra": "french",
            "fr": "french",
            "spa": "es",
            "es": "es",
            "ita": "it",
            "it": "it",
            "por": "pt",
            "pt": "pt",
            "rus": "cyrillic",
            "ru": "cyrillic",
            "hin": "devanagari",
            "hi": "devanagari",
            "ara": "arabic",
            "ar": "arabic",
            "jpn": "japan",
            "ja": "japan",
            "kor": "korean",
            "ko": "korean",
            "chi_sim": "ch",
            "zh": "ch",
        }
        return aliases.get(languages[0].lower(), languages[0].lower())

    @classmethod
    def _extract_rapidocr_result(cls, results: list[Any]) -> tuple[list[str], list[float]]:
        texts: list[str] = []
        confidence_values: list[float] = []
        for result in results:
            if isinstance(result, list | tuple) and len(result) >= 3 and isinstance(result[1], str):
                # RapidOCR format: [box, text, confidence]
                text = sanitize_document_text(result[1]).strip()
                if text:
                    texts.append(text)
                    confidence_values.extend(cls._parse_confidences([result[2]]))
                continue
            if cls._extract_legacy_result(result, texts, confidence_values):
                continue
            payload = cls._result_mapping(result)
            if not payload:
                continue
            nested = payload.get("res")
            if isinstance(nested, Mapping):
                payload = nested
            raw_texts = payload.get("rec_texts", [])
            raw_scores = payload.get("rec_scores", [])
            result_texts = [
                sanitize_document_text(str(value)).strip()
                for value in raw_texts
                if value is not None
            ]
            texts.extend(value for value in result_texts if value)
            confidence_values.extend(cls._parse_confidences(raw_scores))
        return texts, confidence_values

    @staticmethod
    def _extract_legacy_result(
        result: Any,
        texts: list[str],
        confidence_values: list[float],
    ) -> bool:
        """Read PaddleOCR 2.x ``ocr()`` line results without trusting input data."""
        if not isinstance(result, list):
            return False

        found_line = False
        for line in result:
            if not isinstance(line, list | tuple) or len(line) < 2:
                continue
            recognized = line[1]
            if not isinstance(recognized, list | tuple) or len(recognized) < 2:
                continue
            text = sanitize_document_text(str(recognized[0])).strip()
            if not text:
                continue
            texts.append(text)
            confidence_values.extend(OcrService._parse_confidences([recognized[1]]))
            found_line = True
        return found_line

    @staticmethod
    def _result_mapping(result: Any) -> Mapping[str, Any] | None:
        if isinstance(result, Mapping):
            return result
        for attribute in ("json", "res"):
            value = getattr(result, attribute, None)
            if callable(value):
                value = value()
            if isinstance(value, str):
                try:
                    value = json.loads(value)
                except json.JSONDecodeError:
                    continue
            if isinstance(value, Mapping):
                return value
        try:
            value = dict(result)
        except (TypeError, ValueError):
            return None
        return value if isinstance(value, Mapping) else None

    def _load_image(self, *, payload: bytes) -> Any:
        try:
            from PIL import Image
        except Exception as exc:  # noqa: BLE001
            raise ApiError(
                code="OCR_UNAVAILABLE",
                message="Pillow is required for OCR image decoding.",
                status_code=503,
            ) from exc

        try:
            image = Image.open(BytesIO(payload))
            image.load()
            return image
        except Exception as exc:  # noqa: BLE001
            raise ApiError(
                code="IMAGE_PARSE_FAILED",
                message="Failed to parse image payload.",
                status_code=422,
            ) from exc

    def _guard_dimensions(self, width: int, height: int) -> None:
        pixels = width * height
        if width > self.settings.ocr_max_image_width or height > self.settings.ocr_max_image_height:
            raise ApiError(
                code="IMAGE_PARSE_FAILED",
                message="Image dimensions exceed OCR safety limits.",
                status_code=422,
                details={
                    "max_width": self.settings.ocr_max_image_width,
                    "max_height": self.settings.ocr_max_image_height,
                },
            )
        if pixels > self.settings.ocr_max_image_pixels:
            raise ApiError(
                code="IMAGE_PARSE_FAILED",
                message="Image pixel count exceeds OCR safety limits.",
                status_code=422,
                details={"max_pixels": self.settings.ocr_max_image_pixels},
            )

    @staticmethod
    def _parse_confidences(raw_confidences: list[object]) -> list[float]:
        values: list[float] = []
        for raw in raw_confidences:
            try:
                numeric = float(str(raw))
            except (TypeError, ValueError):
                continue
            if numeric < 0:
                continue
            if numeric > 1.0:
                numeric /= 100.0
            values.append(min(numeric, 1.0))
        return values
