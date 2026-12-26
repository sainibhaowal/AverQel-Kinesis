# Integration Tests (`backend/tests/integration`)

## Overview

`tests/integration/` holds 91 multi-component and database-backed integration test modules organized into **9 domain subfolders** mirroring `backend/app/`.

## Subfolder Map

| Subfolder | Files | Scope |
| --- | --- | --- |
| `auth/` | 3 | Auth sessions, login/token lifecycle, RBAC integration. |
| `deepspace/` | 20 | DeepSpace orchestration, workflows, subagents, workspace, API routes. |
| `documents/` | 4 | Document storage, collections, deletion, and lifecycle integration. |
| `general/` | 16 | Cross-domain integration tests. |
| `ingestion/` | 7 | End-to-end ingestion job and pipeline integration. |
| `integrations/` | 13 | Connectors, OAuth, and MCP runtime integration. |
| `providers/` | 16 | Provider management, secrets, assignments, and model sync integration. |
| `query/` | 6 | Grounded query, citations, and retrieval integration. |
| `system/` | 6 | Admin, feedback, support, notifications, storage, and metrics integration. |

## Isolation Requirement

Database-backed tests (`db` / `db_commit`) require an explicitly disposable local test database, cache, and object store. See [`../../docs/security/isolated-test-runs.md`](../../docs/security/isolated-test-runs.md).
