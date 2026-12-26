"""Local in-process CPU ONNX embedding and reranking services."""

from __future__ import annotations

import hashlib
import logging
import struct
import time
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any, Literal

from sqlalchemy.orm import Session

from app.core.averqel_home import averqel_models_path, averqel_rerankers_path
from app.core.config import Settings
from app.core.errors import ApiError
from app.local_vector.onnx_runtime import (
    OnnxEmbeddingModel,
    OnnxRerankerModel,
    install_local_onnx_model,
    is_onnx_model_dir_ready,
)
from app.providers.services.capabilities.builtin_local_models import (
    local_model_inference_unsupported_reason,
)
from app.system.services.metrics_service import (
    EMBEDDING_PROVIDER_FAILURES_TOTAL,
    EMBEDDING_PROVIDER_LATENCY_SECONDS,
)

logger = logging.getLogger(__name__)

UTC = getattr(datetime, "UTC", UTC)

# ---------------------------------------------------------------------------
# Model Management
# ---------------------------------------------------------------------------

_EMBEDDING_MODELS: dict[str, Any] = {}
_RERANKER_MODELS: dict[str, Any] = {}
_MODEL_LOAD_LOCKS: dict[str, Any] = {}


def _get_model_lock(model_id: str) -> Any:
    import threading

    if model_id not in _MODEL_LOAD_LOCKS:
        _MODEL_LOAD_LOCKS[model_id] = threading.Lock()
    return _MODEL_LOAD_LOCKS[model_id]


def _resolve_embedding_model_path(model_name: str) -> Path | None:
    """Check if model exists under the app's local embedding model directory."""
    models_dir = averqel_models_path()
    for safe_name in (
        model_name.replace("/", "--").replace(":", "--"),
        model_name.replace("/", "-").replace(":", "-"),
    ):
        model_dir = models_dir / safe_name
        if _is_loadable_model_dir(model_dir):
            return model_dir
    return None


def _resolve_reranker_model_path(model_name: str) -> Path | None:
    """Check if reranker exists under the app's local reranker model directory."""
    models_dir = averqel_rerankers_path()
    for safe_name in (
        model_name.replace("/", "--").replace(":", "--"),
        model_name.replace("/", "-").replace(":", "-"),
    ):
        model_dir = models_dir / safe_name
        if _is_loadable_model_dir(model_dir):
            return model_dir
    return None


def _is_loadable_model_dir(path: Path) -> bool:
    return is_onnx_model_dir_ready(path)


def load_local_embedding_model(model_name: str, settings: Settings) -> Any:
    """Load the built-in CPU ONNX embedding model locally."""
    global _EMBEDDING_MODELS
    del settings

    unsupported_reason = local_model_inference_unsupported_reason()
    if unsupported_reason is not None:
        raise ApiError(
            code="LOCAL_MODEL_INFERENCE_UNAVAILABLE",
            message=unsupported_reason,
            status_code=503,
        )

    if model_name in _EMBEDDING_MODELS:
        return _EMBEDDING_MODELS[model_name]

    lock = _get_model_lock(f"embed:{model_name}")
    with lock:
        if model_name in _EMBEDDING_MODELS:
            return _EMBEDDING_MODELS[model_name]

        local_path = _resolve_embedding_model_path(model_name)
        if not local_path:
            raise ApiError(
                code="EMBEDDING_MODEL_NOT_INSTALLED",
                message=(
                    f"The local embedding model {model_name} is not installed in "
                    "~/.averqel-harness/models/embeddings."
                ),
                status_code=503,
            )

        try:
            logger.info("Loading local CPU ONNX embedding model from %s", local_path)
            model = OnnxEmbeddingModel(local_path)
            _EMBEDDING_MODELS[model_name] = model
            return model
        except Exception as exc:
            if isinstance(exc, ApiError):
                raise
            raise ApiError(
                code="EMBEDDING_MODEL_LOAD_FAILED",
                message=f"Could not load local ONNX embedding model {model_name}",
                status_code=503,
            ) from exc


def load_local_reranker_model(model_name: str, settings: Settings) -> Any:
    """Load the built-in CPU ONNX reranker model locally."""
    global _RERANKER_MODELS
    del settings

    unsupported_reason = local_model_inference_unsupported_reason()
    if unsupported_reason is not None:
        raise ApiError(
            code="LOCAL_MODEL_INFERENCE_UNAVAILABLE",
            message=unsupported_reason,
            status_code=503,
        )

    if model_name in _RERANKER_MODELS:
        return _RERANKER_MODELS[model_name]

    lock = _get_model_lock(f"rerank:{model_name}")
    with lock:
        if model_name in _RERANKER_MODELS:
            return _RERANKER_MODELS[model_name]

        local_path = _resolve_reranker_model_path(model_name)
        if not local_path:
            raise ApiError(
                code="RERANKER_MODEL_NOT_INSTALLED",
                message=(
                    f"The local reranker model {model_name} is not installed in "
                    "~/.averqel-harness/models/rerankers."
                ),
                status_code=503,
            )

        try:
            logger.info("Loading local CPU ONNX reranker model from %s", local_path)
            model = OnnxRerankerModel(local_path)
            _RERANKER_MODELS[model_name] = model
            return model
        except Exception as exc:
            if isinstance(exc, ApiError):
                raise
            raise ApiError(
                code="RERANKER_MODEL_LOAD_FAILED",
                message=f"Could not load local ONNX reranker model {model_name}",
                status_code=503,
            ) from exc


def download_embedding_model(model_name: str, settings: Settings) -> Path:
    """Ensure the built-in CPU ONNX embedding model is installed locally."""
    del settings
    unsupported_reason = local_model_inference_unsupported_reason()
    if unsupported_reason is not None:
        raise ApiError(
            code="LOCAL_MODEL_INFERENCE_UNAVAILABLE",
            message=unsupported_reason,
            status_code=503,
        )
    install_local_onnx_model("embedding")
    return averqel_models_path() / model_name.replace("/", "--")


def download_reranker_model(model_name: str, settings: Settings) -> Path:
    """Ensure the built-in CPU ONNX reranker model is installed locally."""
    del settings
    unsupported_reason = local_model_inference_unsupported_reason()
    if unsupported_reason is not None:
        raise ApiError(
            code="LOCAL_MODEL_INFERENCE_UNAVAILABLE",
            message=unsupported_reason,
            status_code=503,
        )
    install_local_onnx_model("reranker")
    return averqel_rerankers_path() / model_name.replace("/", "--")


# ---------------------------------------------------------------------------
# Embedding Service
# ---------------------------------------------------------------------------


class RetryableEmbeddingError(Exception):
    pass


class NonRetryableEmbeddingError(Exception):
    pass


class EmbeddingProviderNotConfiguredError(NonRetryableEmbeddingError):
    pass


@dataclass(slots=True, frozen=True)
class EmbeddingRunMetadata:
    provider: str
    model: str
    provider_config_id: uuid.UUID | None = None
    source: str = "local"
    fallback_used: bool = False
    failure_code: str | None = None
    failure_message_redacted: str | None = None


@dataclass(slots=True, frozen=True)
class EmbeddingRunResult:
    vectors: list[list[float]]
    metadata: EmbeddingRunMetadata


class LocalEmbeddingService:
    """In-process embedding service using sentence-transformers."""

    _state: dict[str, Any] = {"failures": 0, "opened_until": None}

    def __init__(self, settings: Settings, db: Session | None = None) -> None:
        self.settings = settings
        self.db = db
        self._last_run_metadata: EmbeddingRunMetadata | None = None
        self._last_failure_context: dict[str, Any] | None = None

    def embed_many(
        self,
        texts: list[str],
        *,
        tenant_id: uuid.UUID | None = None,
        workspace_id: uuid.UUID | None = None,
        actor_user_id: uuid.UUID | None = None,
        input_type: Literal["query", "passage"] = "passage",
    ) -> list[list[float]]:
        self._last_run_metadata = None
        self._last_failure_context = None

        try:
            self._guard_circuit_state()
            return self._embed_with_retry(
                texts,
                tenant_id=tenant_id,
                workspace_id=workspace_id,
                actor_user_id=actor_user_id,
                input_type=input_type,
            )
        except Exception as exc:
            self._record_failure()
            EMBEDDING_PROVIDER_FAILURES_TOTAL.labels(reason="unexpected").inc()
            raise ApiError(
                code="EMBEDDING_PROVIDER_UNAVAILABLE",
                message="Local embedding provider request failed.",
                status_code=503,
                details=self._last_failure_context or {},
            ) from exc

    def embed_many_with_metadata(
        self,
        texts: list[str],
        *,
        tenant_id: uuid.UUID | None = None,
        workspace_id: uuid.UUID | None = None,
        actor_user_id: uuid.UUID | None = None,
        input_type: Literal["query", "passage"] = "passage",
    ) -> EmbeddingRunResult:
        vectors = self.embed_many(
            texts,
            tenant_id=tenant_id,
            workspace_id=workspace_id,
            actor_user_id=actor_user_id,
            input_type=input_type,
        )
        metadata = self._last_run_metadata or EmbeddingRunMetadata(
            provider="local",
            model=self.settings.embedding_model,
            source="local",
        )
        return EmbeddingRunResult(vectors=vectors, metadata=metadata)

    def _embed_with_retry(
        self,
        texts: list[str],
        *,
        tenant_id: uuid.UUID | None = None,
        workspace_id: uuid.UUID | None = None,
        actor_user_id: uuid.UUID | None = None,
        input_type: Literal["query", "passage"] = "passage",
    ) -> list[list[float]]:
        from tenacity import (
            Retrying,
            retry_if_exception_type,
            stop_after_attempt,
            wait_exponential_jitter,
        )

        retryer = Retrying(
            retry=retry_if_exception_type(RetryableEmbeddingError),
            stop=stop_after_attempt(self.settings.provider_retry_attempts),
            wait=wait_exponential_jitter(initial=1, max=8),
            reraise=True,
        )
        for attempt in retryer:
            with attempt:
                return self._embed_local(
                    texts,
                    tenant_id=tenant_id,
                    workspace_id=workspace_id,
                    actor_user_id=actor_user_id,
                    input_type=input_type,
                )
        raise ApiError(
            code="EMBEDDING_PROVIDER_UNAVAILABLE",
            message="Local embedding retry policy exhausted.",
            status_code=503,
        )

    def _embed_deterministic_fallback(
        self,
        texts: list[str],
        *,
        start: float,
        reason: str,
    ) -> list[list[float]]:
        """Generate deterministic normalized vectors when local ML weights are unavailable."""
        from app.ingestion.services.pipeline.embedding_service import EmbeddingService

        fallback_svc = EmbeddingService(self.settings, db=self.db)
        vectors = [fallback_svc._deterministic_vector(text) for text in texts]
        elapsed = time.monotonic() - start
        EMBEDDING_PROVIDER_LATENCY_SECONDS.labels(
            provider="local-deterministic",
            model="hash-v1",
        ).observe(elapsed)
        self._record_success()
        self._last_run_metadata = EmbeddingRunMetadata(
            provider="local-deterministic",
            model="hash-v1",
            source=reason,
        )
        return vectors

    def _embed_local(
        self,
        texts: list[str],
        *,
        tenant_id: uuid.UUID | None = None,
        workspace_id: uuid.UUID | None = None,
        actor_user_id: uuid.UUID | None = None,
        input_type: Literal["query", "passage"] = "passage",
    ) -> list[list[float]]:
        start = time.monotonic()

        # SQLite ingestion and Query share this service. Respect the same
        # tenant/workspace provider assignments and configured API providers
        # as the server-backed embedding path, so documents and queries never
        # silently use different embedding models.
        use_provider_service = self.settings.embedding_provider not in {
            "sentence-transformers",
            "local-deterministic",
        }
        if self.db is not None and tenant_id is not None:
            from app.providers.services.core.selection_service import ProviderSelectionService

            selection = ProviderSelectionService(self.db, self.settings).resolve_embeddings(
                tenant_id=tenant_id,
                workspace_id=workspace_id,
                actor_user_id=actor_user_id,
                record_audit=False,
            )
            use_provider_service = use_provider_service or bool(selection.candidates)

        if use_provider_service:
            from app.ingestion.services.pipeline.embedding_service import EmbeddingService

            service = EmbeddingService(self.settings, db=self.db)
            result = service.embed_many_with_metadata(
                texts,
                tenant_id=tenant_id,
                workspace_id=workspace_id,
                actor_user_id=actor_user_id,
                input_type=input_type,
            )
            vectors = self._validate_vectors(result.vectors)
            metadata = result.metadata
            self._last_run_metadata = EmbeddingRunMetadata(
                provider=metadata.provider,
                model=metadata.model,
                provider_config_id=metadata.provider_config_id,
                source=metadata.source,
                fallback_used=metadata.fallback_used,
                failure_code=metadata.failure_code,
                failure_message_redacted=metadata.failure_message_redacted,
            )
            return vectors

        if self.settings.embedding_provider == "local-deterministic":
            return self._embed_deterministic_fallback(
                texts,
                start=start,
                reason="local_deterministic",
            )

        # Never silently fall back to test-only hash-v1 embeddings in real app runs.
        model = load_local_embedding_model(self.settings.embedding_model, self.settings)

        # Prepare inputs
        if input_type == "query":
            if "qwen3-embedding" in self.settings.embedding_model.lower():
                instruction = (
                    "Instruct: Given a web search query, retrieve relevant passages "
                    "that answer the query\nQuery: "
                )
                texts = [f"{instruction}{text}" for text in texts]
            elif (
                "e5" in self.settings.embedding_model.lower()
                or "bge" in self.settings.embedding_model.lower()
            ):
                texts = [f"query: {t}" for t in texts]

        # Encode
        embeddings = model.encode(
            texts,
            batch_size=self.settings.embedding_batch_size,
            normalize_embeddings=self.settings.embedding_normalize,
            show_progress_bar=False,
            convert_to_numpy=True,
        )

        vectors = self._validate_vectors(embeddings)

        elapsed = time.monotonic() - start
        EMBEDDING_PROVIDER_LATENCY_SECONDS.labels(
            provider="local",
            model=self.settings.embedding_model,
        ).observe(elapsed)

        self._record_success()
        self._last_run_metadata = EmbeddingRunMetadata(
            provider="local",
            model=self.settings.embedding_model,
            source="local",
        )
        return vectors

    def _validate_vectors(self, embeddings: Any) -> list[list[float]]:
        vectors: list[list[float]] = []
        for vec in embeddings:
            vec_list = vec.tolist() if hasattr(vec, "tolist") else list(vec)
            if len(vec_list) != self.settings.embedding_dimension:
                raise NonRetryableEmbeddingError(
                    "Embedding dimension mismatch: expected "
                    f"{self.settings.embedding_dimension}, got {len(vec_list)}"
                )
            vectors.append([float(value) for value in vec_list])
        return vectors

    def _guard_circuit_state(self) -> None:
        opened_until = self._state.get("opened_until")
        if opened_until is None:
            return
        if datetime.now(tz=UTC) < opened_until:
            raise ApiError(
                code="PROVIDER_CIRCUIT_OPEN",
                message="Local embedding circuit breaker is open.",
                status_code=503,
            )
        self._state["opened_until"] = None
        self._state["failures"] = 0

    def _record_failure(self) -> None:
        self._state["failures"] = self._state.get("failures", 0) + 1
        if self._state["failures"] >= self.settings.provider_circuit_breaker_threshold:
            self._state["opened_until"] = datetime.now(tz=UTC) + timedelta(
                seconds=self.settings.provider_circuit_breaker_reset_seconds
            )

    def _record_success(self) -> None:
        self._state["failures"] = 0
        self._state["opened_until"] = None


# ---------------------------------------------------------------------------
# Deterministic Fallback (hash-based)
# ---------------------------------------------------------------------------


def deterministic_embedding(text: str, dimension: int = 384) -> list[float]:
    """Deterministic hash-based embedding for testing/fallback."""
    digest = hashlib.sha256(text.encode("utf-8")).digest()
    values: list[float] = []
    for idx in range(dimension):
        start = (idx * 4) % len(digest)
        chunk = digest[start : start + 4]
        integer_value = struct.unpack("!I", chunk)[0]
        normalized = (integer_value / 2**32) * 2 - 1
        values.append(round(normalized, 7))
    return values
