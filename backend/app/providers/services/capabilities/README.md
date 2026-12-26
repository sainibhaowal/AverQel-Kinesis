# Provider Capabilities & Metadata (`app/providers/services/capabilities`)

## Modules

- `models_catalog.py` — Offline model catalog loader reading `app/providers/data/models_dev_snapshot_*.json.gz` via `Path(__file__).resolve().parents[2] / "data"`.
- `builtin_local_models.py` — Built-in local model definitions.
- `context_window.py` — Context window limit resolution helpers.
- `image_inputs.py` — Vision/image input serialization helpers.
- `reasoning_capabilities.py` — Per-model reasoning capability discovery.
- `reasoning_cache.py` — Durable reasoning capability cache.
- `tool_definitions.py` — Cross-provider tool schema serialization.
- `usage_normalizer.py` — Normalized token/cost usage extraction.
