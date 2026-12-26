# Connector Services (`app/integrations/services/connectors`)

## Modules

- `connector_service.py` — Core connector CRUD and lifecycle management.
- `connector_orchestrator/` — Multi-connector sync orchestration façade package (`health_and_state`, `sync_execution`).
- `connector_oauth_service.py` — Declarative connector OAuth lifecycle.
- `connector_secret_crypto.py` — At-rest encryption/decryption for connector credentials.
- `composio_service.py` — Composio integration adapter.
- `config_utils.py` — Connector configuration normalization and validation.
- `health_utils.py` — Connector health evaluation helpers.
