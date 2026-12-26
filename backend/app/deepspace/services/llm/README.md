# DeepSpace LLM Adapters (`services/llm`)

## Overview

`app/deepspace/services/llm/` defines DeepSpace's internal LLM adapter interface, call configuration, runtime dispatch, error types, token-meter projection, and protocol-specific adapters (2,168 LOC total). `__init__.py` (182 LOC) is the curated public façade.

## Architectural Decision: Keep Root Core Files Flat

The 6 core modules (`adapter.py`, `brand.py`, `call_config.py`, `error.py`, `runtime.py`, `types.py`) intentionally remain directly under `llm/` because they form the shared core contract imported by the provider subpackages (`deepseek/`, `pi_ai/`, `token_meter/`).

## Directory Tree

```text
app/deepspace/services/llm/
├── __init__.py               # Public export façade (182 LOC)
├── README.md
├── adapter.py                # Base LLM adapter contract (90 LOC)
├── brand.py                  # Branded/nominal LLM types (39 LOC)
├── call_config.py            # Per-call configuration normalization (33 LOC)
├── error.py                  # Normalized LLM error types (131 LOC)
├── runtime.py                # Runtime adapter dispatch layer (680 LOC)
├── types.py                  # Shared message/tool/stream data types (388 LOC)
├── deepseek/
│   ├── __init__.py
│   └── adapter.py            # DeepSeek protocol adapter (306 LOC)
├── pi_ai/
│   ├── __init__.py
│   └── adapter.py            # Pi AI protocol adapter (231 LOC)
└── token_meter/
    ├── __init__.py
    └── projection.py         # Token usage & context projection (88 LOC)
```
