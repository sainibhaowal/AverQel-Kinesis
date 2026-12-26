# Application Package (`backend/app`)

## Overview

`backend/app/` is the Python runtime package for AverQel Kinesis. It organizes backend responsibilities into 13 bounded packages separating shared infrastructure (`core`, `platform`, `realtime`, `local_vector`, `inference`) from business domains (`auth`, `documents`, `ingestion`, `integrations`, `providers`, `query`, `system`, `deepspace`).

## Composition Root

- `main.py` defines `create_app()` and exports the module-level ASGI instance `app`.
- Responsibilities include:
  - Logging, OpenTelemetry, and SQLAlchemy instrumentation initialization.
  - CORS policy construction (explicit origins plus loopback regex for packaged desktop renderers).
  - Outbound HTTP proxy policy installation/restoration on startup/shutdown.
  - Lifecycle startup/shutdown for DeepSpace plugin HMR, local SearXNG runtime, Typert capability introspection, native process containment, DeepSpace storage hub, subagent providers, local schedule dispatchers, session telemetry, and SSH RPC pooling.
  - Router registration under `settings.api_prefix`.
  - Compatibility routes for `/collections` (`GET`, `POST`).

## Package Directory Map (L2)

| Package | Role | Standard Subpackages | Python Files |
| --- | --- | --- | --- |
| [`core/`](core/README.md) | Cross-cutting runtime config, logging, errors, middleware, paths, proxy, lazy imports | Flat modules | 15 |
| [`platform/`](platform/README.md) | Infrastructure adapters (SQLAlchemy DB, SQLite compat, model registry, Celery, embedded Redis) | `database/`, `worker/` | 9 |
| [`auth/`](auth/README.md) | Authentication, RBAC, tenancy, API keys, OAuth identity, token/session revocation | `models/`, `repositories/`, `schemas/`, `services/` + flat core modules | 31 |
| [`documents/`](documents/README.md) | Canonical documents, chunks, embeddings, collections, notifications, security, deletion lifecycle | `api/`, `models/`, `repositories/`, `schemas/`, `services/`, `workers/` | 34 |
| [`ingestion/`](ingestion/README.md) | File parsing, extractors, OCR, audio transcription, chunking, embedding, security scanning | `models/`, `repositories/`, `services/` (`extractors/`, `security/`), `workers/` | 38 |
| [`integrations/`](integrations/README.md) | External connectors, OAuth, MCP runtime/catalog/security, built-in and web connectors | `api/`, `catalog/`, `models/`, `repositories/`, `schemas/`, `services/` (`builtin/`, `web/`), `workers/` | 45 |
| [`providers/`](providers/README.md) | LLM/embedding/reranker/search provider registry, model catalog, secrets crypto, OAuth, health | `api/`, `data/`, `models/`, `repositories/`, `schemas/`, `services/` | 70 |
| [`query/`](query/README.md) | Grounded RAG and read-only agentic retrieval runtime, streaming planner, citations | `api/`, `models/`, `repositories/`, `schemas/`, `services/`, `workers/` | 54 |
| [`deepspace/`](deepspace/README.md) | Agentic workspace runtime, chat loop, tools, subagents, workflows, terminals, SSH, sandbox, SDK, CLI, Typert | `api/`, `cli/`, `integrations/`, `memory/`, `models/`, `plugins/`, `repositories/`, `schemas/`, `sdk/`, `services/`, `skill_assets/`, `typert/`, `utils/`, `workers/` | 421 |
| [`system/`](system/README.md) | Admin, health, capabilities, metrics, analytics, plans, storage lifecycle/quotas, support, feedback, notifications, audit | `api/`, `models/`, `repositories/`, `schemas/`, `services/`, `workers/` | 64 |
| [`realtime/`](realtime/README.md) | WebSocket transport endpoint and internal event bus | Flat modules | 3 |
| [`inference/`](inference/README.md) | Standalone inference server runtime and schemas | `schemas/` + flat entry modules | 4 |
| [`local_vector/`](local_vector/README.md) | Embedded local vector/ONNX runtime and retrieval primitives | Flat modules | 7 |

## Standard Domain Layer Convention

Full domain packages follow a six-layer internal structure:

| Subpackage | Responsibility | Allowed Dependencies |
| --- | --- | --- |
| `api/` | FastAPI routers, HTTP/SSE/WebSocket contracts, dependency wiring | `schemas/`, `services/`, `auth.dependencies`, `platform.database.session` |
| `schemas/` | Pydantic request/response models and transport contracts | `core/`, stdlib, Pydantic |
| `services/` | Business logic, orchestration, domain policies, external adapters | `repositories/`, `models/`, `core/`, `platform/`, explicitly exported sibling domain services |
| `repositories/` | Data-access queries scoped by tenant/user boundaries | `models/`, SQLAlchemy `Session` |
| `models/` | SQLAlchemy ORM entity definitions registered in `platform/database/model_registry.py` | `platform.database.base`, SQLAlchemy |
| `workers/` | Background tasks (Celery tasks and local in-process dispatchers) | `services/`, `repositories/`, `platform.worker` |

## Cross-Cutting Structural Audit Notes

1. **Package Hygiene:** All Python source directories under `backend/app/` declare explicit `__init__.py` package markers, and unused empty placeholder directories have been removed.
2. **Service Concentration:** `app/deepspace/services/` contains ~170 direct modules alongside 7 active/stub subpackages; see [`deepspace/services/README.md`](deepspace/services/README.md) for the functional subsystem grouping.
3. **Mypy Quarantine List:** Legacy nonexistent override paths have been pruned from `backend/pyproject.toml` `[tool.mypy.overrides]`.
