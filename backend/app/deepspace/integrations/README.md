# DeepSpace Integrations (`app/deepspace/integrations`)

## Overview

`app/deepspace/integrations/` holds proxy adapters and export utilities connecting DeepSpace to external client/Codex runtimes and export formats.

## Module Layout

| File | Responsibility |
| --- | --- |
| `__init__.py` | Package marker. |
| `client_proxy.py` | Proxy adapter for external client execution requests. |
| `codex_proxy.py` | Proxy adapter for Codex runtime integration. |
| `export_service.py` | Conversation and artifact export formatting service. |
