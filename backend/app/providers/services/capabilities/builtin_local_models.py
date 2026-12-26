from __future__ import annotations

from pathlib import Path

BUILTIN_EMBEDDING_MODEL_ID = "Qwen/Qwen3-Embedding-0.6B"
BUILTIN_EMBEDDING_DIMENSION = 1024
BUILTIN_EMBEDDING_CONTEXT_WINDOW = 32768

BUILTIN_RERANKER_MODEL_ID = "Qwen/Qwen3-Reranker-0.6B"
BUILTIN_RERANKER_CONTEXT_WINDOW = 32768

_BUILTIN_EMBEDDING_MODELS: dict[str, tuple[str, int]] = {
    BUILTIN_EMBEDDING_MODEL_ID: (
        "embeddings/Qwen--Qwen3-Embedding-0.6B",
        BUILTIN_EMBEDDING_DIMENSION,
    ),
}

_BUILTIN_RERANKER_MODELS: dict[str, str] = {
    BUILTIN_RERANKER_MODEL_ID: "rerankers/Qwen--Qwen3-Reranker-0.6B",
}


def local_model_inference_unsupported_reason(
    *, sys_platform: str | None = None, platform_machine: str | None = None
) -> str | None:
    """Local CPU ONNX inference is supported across all desktop targets."""
    del sys_platform, platform_machine
    return None


def get_builtin_embedding_dimension(model_name: str) -> int | None:
    item = _BUILTIN_EMBEDDING_MODELS.get(model_name)
    if item is None:
        return None
    _, dimension = item
    return dimension


def get_builtin_embedding_path(models_root: str, model_name: str) -> Path | None:
    item = _BUILTIN_EMBEDDING_MODELS.get(model_name)
    if item is None:
        return None
    safe_name = model_name.replace("/", "--").replace(":", "--")
    return Path(models_root, "embeddings", safe_name)


def get_builtin_reranker_path(models_root: str, model_name: str) -> Path | None:
    if model_name not in _BUILTIN_RERANKER_MODELS:
        return None
    safe_name = model_name.replace("/", "--").replace(":", "--")
    return Path(models_root, "rerankers", safe_name)
