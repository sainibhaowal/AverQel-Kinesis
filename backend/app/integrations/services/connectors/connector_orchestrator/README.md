# `connector_orchestrator` Package

Façade package composing `ConnectorOrchestrator` (split from `connector_orchestrator.py`). All callers continue importing `ConnectorOrchestrator` from `app.integrations.services.connectors.connector_orchestrator`.

## Structure

| Module | LOC | Responsibility |
| --- | --- | --- |
| `__init__.py` | 34 | Composes `ConnectorOrchestrator` from `_ConnectorHealthMixin` and `_ConnectorSyncMixin`. |
| `shared.py` | 79 | Shared imports and `_notify_user` helper. |
| `health_and_state.py` | 503 | `_ConnectorHealthMixin`: health-state parsing, circuit-breaker evaluation, cached snapshot decoration, checkpoint updates, and `validate_connector_health`. |
| `sync_execution.py` | 1,198 | `_ConnectorSyncMixin`: retry/error classification, response and audit builders, secret hydration, activity logging, and `sync_connector`. |
