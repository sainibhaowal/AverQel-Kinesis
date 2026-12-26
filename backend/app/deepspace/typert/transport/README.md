# Typert Transport (`app/deepspace/typert/transport`)

## Modules

- `api.py` — FastAPI `router` and `stream_router` mounted in `app/main.py`.
- `service.py` — `get_typert_service()` lifecycle coordinator (`start`/`stop` in `app/main.py`).
- `streams.py` — Capability change and execution event streaming.
- `bridge.py` — Internal bridge between Typert capabilities and DeepSpace runtime.
- `remote.py` — Remote capability transport helpers.
