# Unit Tests (`backend/tests/unit`)

## Overview

`tests/unit/` holds 398 unit test modules organized into **13 domain subfolders** mirroring `backend/app/`, plus the root helper script `run_utils_tests.py`. Most modules carry the `unit_no_db` pytest marker.

## Subfolder Map

| Subfolder | Files | Scope |
| --- | --- | --- |
| `auth/` | 4 | Authentication, RBAC, tenancy, and API key unit tests. |
| `core/` | 10 | Config, errors, logging, proxy, home paths, console output, dev server. |
| `deepspace/` | 218 | DeepSpace runtime, services, tools, plugins, sessions, workflows, SSH, sandbox, CLI, Typert. |
| `documents/` | 6 | Document CRUD, collections, smart collections, PDF render, webhooks. |
| `general/` | 51 | Cross-domain, release manifest/version, benchmark helper, and miscellaneous unit tests. |
| `ingestion/` | 15 | Extractors, OCR, chunking, parsing, table extraction, audio, vision, security scanning. |
| `integrations/` | 17 | Connectors, MCP runtime/catalog/security, URL reader, Composio. |
| `local_vector/` | 2 | Local vector runtime and ONNX helpers. |
| `platform/` | 5 | Alembic revision graph, SQLite setup/repair, Celery/worker tasks. |
| `providers/` | 36 | Provider registry, secrets crypto, OAuth, model discovery, reasoning, search providers. |
| `query/` | 21 | Query agent, streaming planner, retrieval, reranking, vector indexes, datasets, synthesis. |
| `realtime/` | 1 | WebSocket authentication and realtime event bus. |
| `system/` | 11 | Admin, audit, cache, notifications, SMTP, storage quotas, vitals, system schemas. |

## Execution

```bash
cd backend && .venv/bin/pytest -m unit_no_db tests/unit/<domain>/ -q
```
