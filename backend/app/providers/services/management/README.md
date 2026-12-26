# Provider Management (`app/providers/services/management`)

## Modules

- `provider_management_service.py` — Provider configuration CRUD and assignment lifecycle.
- `provider_models_service.py` — Model discovery and cache synchronization.
- `provider_health_service.py` — Provider health probes and status diagnostics.
- `provider_oauth_service.py` — OAuth connection flows for supported providers.
- `provider_secret_service.py` — Tenant/user-scoped provider secret persistence.
- `provider_secret_crypto.py` — At-rest encryption/decryption for provider API keys and tokens.
