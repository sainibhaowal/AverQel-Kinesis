# Providers Package (`backend/app/providers`)

## Overview

`app/providers/` owns the registry and lifecycle for external and local AI model providers (chat/LLM, embedding, reranking, and web search). It manages encrypted provider credentials, OAuth flows, model catalog snapshots, capability discovery, context-window metadata, reasoning capability detection, health checks, usage normalization, and active model assignment selection.

## Directory Layout

```text
app/providers/
├── __init__.py
├── api/
│   ├── __init__.py
│   └── providers.py                 # Provider configuration, secret, assignment, OAuth, and model HTTP router
├── data/
│   └── models_dev_snapshot_*.json.gz # Compressed offline model metadata snapshot shards (0..6)
├── models/
│   ├── __init__.py
│   ├── provider_assignment.py       # Feature-to-provider/model assignment entity
│   ├── provider_config.py           # Provider configuration entity
│   ├── provider_health_check.py     # Health probe result entity
│   ├── provider_model_cache.py      # Cached discovered model catalog entity
│   ├── provider_reembedding_job.py  # Re-embedding migration tracking entity
│   ├── provider_secret.py           # Encrypted API key / OAuth credential entity
│   └── provider_usage_record.py     # Token/cost usage metering entity
├── repositories/
│   ├── __init__.py
│   ├── provider_assignments.py
│   ├── provider_configs.py
│   ├── provider_health_checks.py
│   ├── provider_model_cache.py
│   ├── provider_secrets.py
│   └── provider_usage_records.py
├── schemas/
│   ├── __init__.py
│   ├── assignments.py
│   ├── common.py
│   ├── configs.py
│   ├── health.py
│   ├── models.py
│   ├── oauth.py
│   └── secrets.py
└── services/
    ├── __init__.py
    ├── base.py, types.py, registry.py, selection_service.py
    ├── provider_management_service.py, provider_models_service.py
    ├── provider_health_service.py, provider_oauth_service.py
    ├── provider_secret_service.py, provider_secret_crypto.py
    ├── models_catalog.py, builtin_local_models.py
    ├── context_window.py, image_inputs.py, tool_definitions.py
    ├── reasoning_cache.py, reasoning_capabilities.py
    ├── usage_normalizer.py, url_resolution.py
    ├── openai_compatible.py, openai_compatible_config.py
    ├── openai_codex_provider.py, openai_codex_config.py
    ├── codex_chatgpt_oauth.py, codex_cli_runtime.py
    ├── anthropic_provider.py, google_provider.py, cohere_provider.py
    ├── openrouter_provider.py, opencode_zen_provider.py
    ├── opencode_cli_provider.py, opencode_cli_runtime.py
    ├── antigravity_cli_provider.py, antigravity_cli_runtime.py
    ├── manus_agent_provider.py
    ├── ollama_provider.py, lmstudio_provider.py
    ├── local_desktop_provider.py, local_deterministic_provider.py
    ├── sentence_transformers_provider.py
    └── searxng_provider.py, searxng_runtime.py, tavily_provider.py
```

## Security and Runtime Notes

- Provider credentials are encrypted at rest via `provider_secret_crypto.py`. API responses must never return plaintext keys or tokens.
- `searxng_runtime.py` manages the optional local SearXNG sidecar lifecycle started and stopped by `app/main.py`.
- `data/models_dev_snapshot_*.json.gz` supplies offline capability/context-window metadata bundled with desktop builds.
