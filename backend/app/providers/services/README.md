# Provider Services (`app/providers/services`)

## Overview

`app/providers/services/` implements the AI provider registry, management, capability discovery, cloud/local model adapters, and CLI/search runtimes across **5 cohesive subpackages**. Only `__init__.py` and `README.md` remain at root.

## Directory Tree

```text
app/providers/services/
├── __init__.py
├── README.md
├── core/                         # Base contracts, registry, selection, URL resolution (5 modules)
│   ├── __init__.py
│   ├── README.md
│   ├── base.py
│   ├── registry.py
│   ├── selection_service.py
│   ├── types.py
│   └── url_resolution.py
├── management/                   # Health, CRUD, models, OAuth, encrypted secrets (6 modules)
│   ├── __init__.py
│   ├── README.md
│   ├── provider_health_service.py
│   ├── provider_management_service.py
│   ├── provider_models_service.py
│   ├── provider_oauth_service.py
│   ├── provider_secret_crypto.py
│   └── provider_secret_service.py
├── capabilities/                 # Catalog, context window, reasoning, tools, usage (8 modules)
│   ├── __init__.py
│   ├── README.md
│   ├── builtin_local_models.py
│   ├── context_window.py
│   ├── image_inputs.py
│   ├── models_catalog.py
│   ├── reasoning_cache.py
│   ├── reasoning_capabilities.py
│   ├── tool_definitions.py
│   └── usage_normalizer.py
├── adapters/                     # Cloud, OpenAI-compatible, and local model adapters (16 modules)
│   ├── __init__.py
│   ├── README.md
│   ├── anthropic_provider.py
│   ├── codex_chatgpt_oauth.py
│   ├── cohere_provider.py
│   ├── google_provider.py
│   ├── lmstudio_provider.py
│   ├── local_desktop_provider.py
│   ├── local_deterministic_provider.py
│   ├── manus_agent_provider.py
│   ├── ollama_provider.py
│   ├── openai_codex_config.py
│   ├── openai_codex_provider.py
│   ├── openai_compatible.py
│   ├── openai_compatible_config.py
│   ├── opencode_zen_provider.py
│   ├── openrouter_provider.py
│   └── sentence_transformers_provider.py
└── runtimes/                     # CLI-backed and web search provider runtimes (8 modules)
    ├── __init__.py
    ├── README.md
    ├── antigravity_cli_provider.py
    ├── antigravity_cli_runtime.py
    ├── codex_cli_runtime.py
    ├── opencode_cli_provider.py
    ├── opencode_cli_runtime.py
    ├── searxng_provider.py
    ├── searxng_runtime.py
    └── tavily_provider.py
```
