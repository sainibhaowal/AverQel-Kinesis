# `providers` API Router Package

Façade package registering all provider management FastAPI routes on the shared `router` (split from `providers.py`). Preserves exact route order and endpoint names.

## Structure

| Module | LOC | Responsibility |
| --- | --- | --- |
| `__init__.py` | 24 | Façade importing `core_routes` and `oauth_and_secrets` in exact original route order. |
| `shared.py` | 411 | Shared `router`, `_ProviderModelContext`, tenant-scope/DB helpers, and response builders. |
| `core_routes.py` | 857 | Provider CRUD, supported types, local Codex/ONNX status and install, model preview, assignments, health, and model listing/refresh. |
| `oauth_and_secrets.py` | 381 | Reasoning capabilities, model pull, OpenAI OAuth flow/callback/status/disconnect, provider disconnect, token refresh, and secret rotation. |
