"""Pure ONNX Runtime (CPU) inference and explicit built-in model installer.

Replaces PyTorch, sentence-transformers, transformers, and huggingface_hub with
``onnxruntime`` (CPUExecutionProvider) + ``tokenizers`` + ``numpy`` + ``httpx``.
"""

from __future__ import annotations

import json
import os
import threading
import time
from pathlib import Path
from typing import Any

from app.core.averqel_home import (
    averqel_models_path,
    averqel_ocr_models_path,
    averqel_rerankers_path,
)
from app.providers.services.capabilities.builtin_local_models import (
    BUILTIN_EMBEDDING_CONTEXT_WINDOW,
    BUILTIN_EMBEDDING_DIMENSION,
    BUILTIN_EMBEDDING_MODEL_ID,
    BUILTIN_RERANKER_CONTEXT_WINDOW,
    BUILTIN_RERANKER_MODEL_ID,
)

_DOWNLOAD_LOCK = threading.Lock()
_INSTALL_LOCK = threading.Lock()
_DOWNLOAD_STATUS: dict[str, dict[str, Any]] = {
    "ocr": {"downloading": False, "error": None},
    "embedding": {"downloading": False, "error": None},
    "reranker": {"downloading": False, "error": None},
}

_BUILTIN_MODEL_FILES: dict[str, tuple[str, ...]] = {
    BUILTIN_EMBEDDING_MODEL_ID: (
        "config.json",
        "tokenizer.json",
        "onnx/model_quantized.onnx",
    ),
    BUILTIN_RERANKER_MODEL_ID: (
        "config.json",
        "tokenizer.json",
        "onnx/model_quantized.onnx",
    ),
}

_MODEL_BASE_URLS: dict[str, str] = {
    BUILTIN_EMBEDDING_MODEL_ID: "https://huggingface.co/onnx-community/Qwen3-Embedding-0.6B-ONNX/resolve/main",
    BUILTIN_RERANKER_MODEL_ID: "https://huggingface.co/onnx-community/Qwen3-Reranker-0.6B-ONNX/resolve/main",
}


def resolve_onnx_model_file(model_dir: Path) -> Path | None:
    """Locate the ONNX graph file inside a local model directory."""
    for relative in (
        "model.onnx",
        "onnx/model_quantized.onnx",
        "onnx/model_int8.onnx",
        "onnx/model.onnx",
    ):
        candidate = model_dir / relative
        if candidate.is_file():
            return candidate
    return None


def is_onnx_model_dir_ready(model_dir: Path) -> bool:
    """Return True when a local model directory has config, tokenizer, and ONNX weights."""
    return (
        model_dir.is_dir()
        and (model_dir / "config.json").is_file()
        and (model_dir / "tokenizer.json").is_file()
        and resolve_onnx_model_file(model_dir) is not None
    )


def is_ppocrv5_model_ready(model_dir: Path) -> bool:
    """Require both PP-OCRv5 detector and recognizer ONNX weights locally."""
    if not model_dir.is_dir():
        return False
    model_names = {path.name for path in model_dir.rglob("*.onnx") if path.is_file()}
    return any("PP-OCRv5_det_mobile" in name for name in model_names) and any(
        "PP-OCRv5_rec_mobile" in name for name in model_names
    )


def _create_cpu_session(onnx_path: Path) -> Any:
    import onnxruntime as ort

    options = ort.SessionOptions()
    options.graph_optimization_level = ort.GraphOptimizationLevel.ORT_ENABLE_ALL
    options.inter_op_num_threads = 1
    cpu_count = os.cpu_count() or 4
    options.intra_op_num_threads = max(1, min(8, cpu_count))
    return ort.InferenceSession(
        str(onnx_path),
        sess_options=options,
        providers=["CPUExecutionProvider"],
    )


def _load_tokenizer(model_dir: Path, max_length: int) -> Any:
    from tokenizers import Tokenizer

    tokenizer_path = model_dir / "tokenizer.json"
    if not tokenizer_path.is_file():
        raise FileNotFoundError(f"Missing tokenizer.json in {model_dir}")
    tokenizer = Tokenizer.from_file(str(tokenizer_path))
    tokenizer.enable_truncation(max_length=max_length)
    pad_id = tokenizer.token_to_id("<|endoftext|>")
    if pad_id is None:
        pad_id = tokenizer.token_to_id("[PAD]") or 0
    tokenizer.enable_padding(pad_id=pad_id, pad_token="<|endoftext|>")
    return tokenizer


def _build_onnx_feeds(
    session_inputs: list[Any], input_ids: Any, attention_mask: Any
) -> dict[str, Any]:
    import numpy as np

    batch_size = int(input_ids.shape[0])
    feeds: dict[str, Any] = {}
    for inp in session_inputs:
        name = inp.name
        if name == "input_ids":
            feeds[name] = input_ids
        elif name == "attention_mask":
            feeds[name] = attention_mask
        elif name == "token_type_ids":
            feeds[name] = np.zeros_like(input_ids, dtype=np.int64)
        elif name == "position_ids":
            positions = np.maximum(np.cumsum(attention_mask, axis=1) - 1, 0)
            feeds[name] = positions.astype(np.int64)
        elif name.startswith("past_key_values."):
            shape = inp.shape
            heads = shape[1] if len(shape) > 1 and isinstance(shape[1], int) else 8
            head_dim = shape[3] if len(shape) > 3 and isinstance(shape[3], int) else 128
            feeds[name] = np.zeros((batch_size, heads, 0, head_dim), dtype=np.float32)
    return feeds


class OnnxEmbeddingModel:
    """CPU-only ONNX Runtime embedding model compatible with `.encode(...)`."""

    def __init__(
        self, model_dir: Path, *, max_length: int = BUILTIN_EMBEDDING_CONTEXT_WINDOW
    ) -> None:
        onnx_path = resolve_onnx_model_file(model_dir)
        if onnx_path is None:
            raise FileNotFoundError(f"No ONNX model file found in {model_dir}")
        self.model_dir = model_dir
        self.session = _create_cpu_session(onnx_path)
        self.tokenizer = _load_tokenizer(model_dir, max_length=max_length)
        self.session_inputs = list(self.session.get_inputs())

        config_path = model_dir / "config.json"
        config = (
            json.loads(config_path.read_text(encoding="utf-8")) if config_path.is_file() else {}
        )
        model_type = str(config.get("model_type", "")).lower()
        self._use_last_token_pooling = "qwen" in model_type

    def encode(
        self,
        texts: list[str],
        *,
        batch_size: int = 8,
        normalize_embeddings: bool = True,
        show_progress_bar: bool = False,
        convert_to_numpy: bool = True,
    ) -> Any:
        import numpy as np

        del show_progress_bar, convert_to_numpy
        if not texts:
            return np.zeros((0, BUILTIN_EMBEDDING_DIMENSION), dtype=np.float32)

        step = max(int(batch_size or 8), 1)
        all_vectors: list[Any] = []
        for start in range(0, len(texts), step):
            batch = texts[start : start + step]
            encodings = self.tokenizer.encode_batch(batch)
            input_ids = np.asarray([enc.ids for enc in encodings], dtype=np.int64)
            attention_mask = np.asarray([enc.attention_mask for enc in encodings], dtype=np.int64)

            feeds = _build_onnx_feeds(self.session_inputs, input_ids, attention_mask)
            outputs = self.session.run(None, feeds)
            hidden = np.asarray(outputs[0], dtype=np.float32)
            if hidden.ndim == 2:
                pooled = hidden
            elif self._use_last_token_pooling:
                lengths = np.maximum(attention_mask.sum(axis=1) - 1, 0)
                pooled = hidden[np.arange(hidden.shape[0]), lengths]
            else:
                mask = np.expand_dims(attention_mask.astype(np.float32), axis=-1)
                summed = (hidden * mask).sum(axis=1)
                counts = np.maximum(mask.sum(axis=1), 1e-9)
                pooled = summed / counts

            if normalize_embeddings:
                norms = np.linalg.norm(pooled, axis=1, keepdims=True)
                pooled = pooled / np.maximum(norms, 1e-12)
            all_vectors.append(pooled)

        return np.vstack(all_vectors)


_RERANKER_DEFAULT_MAX_LENGTH = min(BUILTIN_RERANKER_CONTEXT_WINDOW, 4096)


class OnnxRerankerModel:
    """CPU-only ONNX Runtime reranker compatible with `.predict(pairs)`."""

    def __init__(self, model_dir: Path, *, max_length: int = _RERANKER_DEFAULT_MAX_LENGTH) -> None:
        onnx_path = resolve_onnx_model_file(model_dir)
        if onnx_path is None:
            raise FileNotFoundError(f"No ONNX model file found in {model_dir}")
        self.model_dir = model_dir
        self.session = _create_cpu_session(onnx_path)
        self.tokenizer = _load_tokenizer(model_dir, max_length=max_length)
        self.session_inputs = list(self.session.get_inputs())
        self._yes_token_id = self.tokenizer.token_to_id("yes")
        self._no_token_id = self.tokenizer.token_to_id("no")
        pad_id = self.tokenizer.token_to_id("<|endoftext|>")
        if pad_id is None:
            pad_id = self.tokenizer.token_to_id("[PAD]") or 0
        self._pad_token_id = int(pad_id)

    def _score_row_logits(self, last: Any) -> float:
        import numpy as np

        if self._yes_token_id is not None and self._no_token_id is not None:
            pair_logits = np.array(
                [last[self._no_token_id], last[self._yes_token_id]],
                dtype=np.float32,
            )
            exp_vals = np.exp(pair_logits - np.max(pair_logits))
            return float(exp_vals[1] / np.sum(exp_vals))
        return float(1.0 / (1.0 + np.exp(-float(np.max(last) - np.mean(last)))))

    def _run_session_with_deadline(self, feeds: dict[str, Any], deadline: float | None) -> Any:
        if deadline is None:
            return self.session.run(None, feeds)[0]

        remaining = deadline - time.monotonic()
        if remaining <= 0:
            raise TimeoutError("Local reranker inference timed out")

        try:
            import onnxruntime as ort

            run_options: Any = ort.RunOptions()
        except ImportError:
            from types import SimpleNamespace

            run_options = SimpleNamespace(terminate=False)

        timer = threading.Timer(remaining, lambda: setattr(run_options, "terminate", True))
        timer.daemon = True
        timer.start()
        try:
            try:
                return self.session.run(None, feeds, run_options=run_options)[0]
            except TypeError:
                return self.session.run(None, feeds)[0]
        except Exception as exc:
            if time.monotonic() >= deadline or run_options.terminate:
                raise TimeoutError("Local reranker inference timed out") from exc
            raise
        finally:
            timer.cancel()

    def predict(
        self,
        pairs: list[tuple[str, str]],
        *,
        batch_size: int = 4,
        timeout_seconds: float | None = None,
        show_progress_bar: bool = False,
    ) -> list[float]:
        import numpy as np

        del show_progress_bar
        if not pairs:
            return []

        deadline = (
            time.monotonic() + float(timeout_seconds)
            if timeout_seconds is not None and float(timeout_seconds) > 0
            else None
        )
        formatted = [
            f'<|im_start|>system\nJudge whether the Document meets the requirements based on the Query and the Instruct provided. Note that the answer can only be "yes" or "no".<|im_end|>\n'
            f"<|im_start|>user\n<Instruct>: Given a web search query, retrieve relevant passages that answer the query\n"
            f"<Query>: {query}\n<Document>: {document}<|im_end|>\n"
            f"<|im_start|>assistant\n<think>\n\n</think>\n\n"
            for query, document in pairs
        ]

        # Encode and trim any tokenizer-level padding so each micro-batch pads only to its own max length.
        encodings = [self.tokenizer.encode(item) for item in formatted]
        trimmed: list[tuple[int, list[int], list[int]]] = []
        for idx, enc in enumerate(encodings):
            real_len = int(sum(enc.attention_mask))
            if real_len <= 0:
                real_len = len(enc.ids)
            trimmed.append((idx, list(enc.ids[:real_len]), list(enc.attention_mask[:real_len])))

        # Sort by token length so similar-length candidates share micro-batches.
        trimmed.sort(key=lambda item: len(item[1]))

        step = max(int(batch_size or 4), 1)
        scores: list[float] = [0.0] * len(pairs)
        for start in range(0, len(trimmed), step):
            if deadline is not None and time.monotonic() >= deadline:
                raise TimeoutError("Local reranker inference timed out")

            batch = trimmed[start : start + step]
            max_len = max(len(ids) for _, ids, _ in batch)
            batch_ids = np.full((len(batch), max_len), self._pad_token_id, dtype=np.int64)
            batch_mask = np.zeros((len(batch), max_len), dtype=np.int64)
            for row_idx, (_, ids, mask) in enumerate(batch):
                seq_len = len(ids)
                batch_ids[row_idx, :seq_len] = ids
                batch_mask[row_idx, :seq_len] = mask

            feeds = _build_onnx_feeds(self.session_inputs, batch_ids, batch_mask)
            logits = np.asarray(self._run_session_with_deadline(feeds, deadline), dtype=np.float32)

            if logits.ndim == 3:
                last_indices = np.maximum(batch_mask.sum(axis=1) - 1, 0)
                last_logits = logits[np.arange(len(batch)), last_indices]
                for row_idx, (orig_idx, _, _) in enumerate(batch):
                    scores[orig_idx] = self._score_row_logits(last_logits[row_idx])
            elif logits.ndim == 2 and logits.shape[1] >= 2:
                for row_idx, (orig_idx, _, _) in enumerate(batch):
                    row = logits[row_idx, :2]
                    exp_vals = np.exp(row - np.max(row))
                    scores[orig_idx] = float(exp_vals[1] / np.sum(exp_vals))
            else:
                flat = logits.reshape(len(batch), -1)
                for row_idx, (orig_idx, _, _) in enumerate(batch):
                    val = float(flat[row_idx, 0])
                    scores[orig_idx] = float(1.0 / (1.0 + np.exp(-val)))

        return scores


def _download_model_files(model_id: str, target_dir: Path) -> None:
    import httpx

    base_url = _MODEL_BASE_URLS[model_id]
    files = _BUILTIN_MODEL_FILES[model_id]
    target_dir.mkdir(parents=True, exist_ok=True)
    with httpx.Client(follow_redirects=True, timeout=120.0) as client:
        for rel_path in files:
            dest = target_dir / rel_path
            if dest.is_file() and dest.stat().st_size > 0:
                continue
            dest.parent.mkdir(parents=True, exist_ok=True)
            tmp_dest = dest.with_suffix(dest.suffix + ".part")
            try:
                with client.stream("GET", f"{base_url}/{rel_path}") as response:
                    response.raise_for_status()
                    with tmp_dest.open("wb") as handle:
                        for chunk in response.iter_bytes(chunk_size=1024 * 256):
                            handle.write(chunk)
                tmp_dest.replace(dest)
            except Exception:
                tmp_dest.unlink(missing_ok=True)
                raise


def get_local_onnx_runtime_status() -> dict[str, Any]:
    """Return readiness status for local CPU ONNX OCR, embedding, and reranker."""
    from importlib.util import find_spec

    embed_dir = averqel_models_path() / BUILTIN_EMBEDDING_MODEL_ID.replace("/", "--")
    rerank_dir = averqel_rerankers_path() / BUILTIN_RERANKER_MODEL_ID.replace("/", "--")
    ocr_package_ready = find_spec("rapidocr") is not None
    ocr_models_dir = averqel_ocr_models_path()
    ocr_ready = ocr_package_ready and is_ppocrv5_model_ready(ocr_models_dir)
    with _DOWNLOAD_LOCK:
        embed_state = dict(_DOWNLOAD_STATUS["embedding"])
        rerank_state = dict(_DOWNLOAD_STATUS["reranker"])
        ocr_state = dict(_DOWNLOAD_STATUS["ocr"])
    return {
        "ocr": {
            "ready": ocr_ready,
            "engine": "rapidocr",
            "detail": (
                "CPU ONNX (PP-OCRv5)"
                if ocr_ready
                else (
                    "RapidOCR not installed"
                    if not ocr_package_ready
                    else "PP-OCRv5 ONNX models not installed"
                )
            ),
            "downloading": bool(ocr_state["downloading"]),
            "error": ocr_state["error"],
            "path": str(ocr_models_dir),
        },
        "embedding": {
            "ready": is_onnx_model_dir_ready(embed_dir),
            "downloading": bool(embed_state["downloading"]),
            "error": embed_state["error"],
            "model_id": BUILTIN_EMBEDDING_MODEL_ID,
            "path": str(embed_dir),
        },
        "reranker": {
            "ready": is_onnx_model_dir_ready(rerank_dir),
            "downloading": bool(rerank_state["downloading"]),
            "error": rerank_state["error"],
            "model_id": BUILTIN_RERANKER_MODEL_ID,
            "path": str(rerank_dir),
        },
    }


def install_local_ocr_model(settings: Any | None = None) -> dict[str, Any]:
    """Download and warm the configured CPU PP-OCRv5 detector and recognizer."""
    if get_local_onnx_runtime_status()["ocr"]["ready"]:
        return get_local_onnx_runtime_status()

    from app.core.config import get_settings
    from app.ingestion.services.processing.ocr_service import _OCR_MODEL_SETUP_LOCK, OcrService

    settings = settings or get_settings()
    with _INSTALL_LOCK:
        with _DOWNLOAD_LOCK:
            _DOWNLOAD_STATUS["ocr"]["downloading"] = True
            _DOWNLOAD_STATUS["ocr"]["error"] = None
        try:
            import numpy as np
            from rapidocr import RapidOCR

            engine = OcrService(settings)._get_rapidocr(RapidOCR)
            # RapidOCR initializes models lazily. A tiny local image forces it
            # to fetch, checksum, and load the configured detector/recognizer.
            with _OCR_MODEL_SETUP_LOCK:
                engine(
                    np.zeros((32, 32, 3), dtype=np.uint8),
                    use_det=True,
                    use_cls=False,
                    use_rec=True,
                )
            if not is_ppocrv5_model_ready(averqel_ocr_models_path()):
                raise RuntimeError("RapidOCR did not install the PP-OCRv5 detector and recognizer")
        except Exception as exc:
            with _DOWNLOAD_LOCK:
                _DOWNLOAD_STATUS["ocr"]["error"] = type(exc).__name__
            raise
        finally:
            with _DOWNLOAD_LOCK:
                _DOWNLOAD_STATUS["ocr"]["downloading"] = False
    return get_local_onnx_runtime_status()


def install_local_onnx_model(kind: str, *, settings: Any | None = None) -> dict[str, Any]:
    """Download and install a built-in CPU ONNX model or PP-OCRv5 runtime."""
    if kind == "ocr":
        return install_local_ocr_model(settings)
    if kind not in {"embedding", "reranker"}:
        raise ValueError(f"Unsupported local ONNX model kind: {kind}")
    model_id = BUILTIN_EMBEDDING_MODEL_ID if kind == "embedding" else BUILTIN_RERANKER_MODEL_ID
    target_dir = (
        averqel_models_path() / model_id.replace("/", "--")
        if kind == "embedding"
        else averqel_rerankers_path() / model_id.replace("/", "--")
    )
    if is_onnx_model_dir_ready(target_dir):
        return get_local_onnx_runtime_status()

    with _INSTALL_LOCK:
        with _DOWNLOAD_LOCK:
            _DOWNLOAD_STATUS[kind]["downloading"] = True
            _DOWNLOAD_STATUS[kind]["error"] = None
        try:
            # Another request may have completed while this request waited.
            if not is_onnx_model_dir_ready(target_dir):
                _download_model_files(model_id, target_dir)
        except Exception as exc:
            with _DOWNLOAD_LOCK:
                _DOWNLOAD_STATUS[kind]["error"] = type(exc).__name__
            raise
        finally:
            with _DOWNLOAD_LOCK:
                _DOWNLOAD_STATUS[kind]["downloading"] = False
    return get_local_onnx_runtime_status()
