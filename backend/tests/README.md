# Backend Test Suite (`backend/tests`)

## Overview

`backend/tests/` organizes automated verification for the AverQel Kinesis backend into 12 purpose-built directories separating database-free unit tests, database/service integration tests, API/contract tests, security isolation suites, performance smoke checks, end-to-end pipelines, tool-calling harnesses, evaluations, fixtures, and platform checks.

Test isolation and database safety requirements are documented in [`../docs/security/isolated-test-runs.md`](../docs/security/isolated-test-runs.md) and [`../docs/platform/03-testing.md`](../docs/platform/03-testing.md).

## Directory Map

| Directory | Files | Purpose |
| --- | --- | --- |
| [`api/`](api/README.md) | 1 `.py` | API endpoint contract tests (`v1/`). |
| [`contract/`](contract/README.md) | 3 `.py` | Error code registry and release error schema contract tests. |
| [`e2e/`](e2e/README.md) | 7 `.py` | Full end-to-end pipeline suites (marked `e2e`). |
| [`evals/`](evals/README.md) | 1 `.md` | Evaluation harness documentation and artifacts. |
| [`fixtures/`](fixtures/README.md) | 3 `.json` | Static replay fixtures (`deepspace_replay/`). |
| [`integration/`](integration/README.md) | 92 `.py` | Multi-component and database-backed integration tests. |
| [`performance/`](performance/README.md) | 3 `.py` | Benchmark smoke checks and latency tests. |
| [`platform/`](platform/README.md) | 2 `.py` | OS/runtime-specific checks (`office/`, `windows/`). |
| [`security/`](security/README.md) | 18 `.py` | Tenant isolation, auth, rate limiting, redaction, and MCP security tests. |
| [`support/`](support/README.md) | 3 `.py` | Shared test helper modules (`datasets`, `ingestion_wait`, `live_provider`). |
| [`tool_calling/`](tool_calling/README.md) | 34 files | Tool-calling recorder, replay, nightly runner, scenario library, and fixtures. |
| [`unit/`](unit/README.md) | 399 `.py` | Fast unit tests (primarily `unit_no_db`). |

## Root Files

- `conftest.py` — Shared pytest fixtures, isolation guards, and bootstrap hooks.
- `__init__.py` — Package marker.

## Pytest Markers (from `backend/pyproject.toml`)

| Marker | Meaning |
| --- | --- |
| `unit_no_db` | Runs without database bootstrap (`pytest -m unit_no_db`). |
| `db` | Requires isolated disposable PostgreSQL/Redis test fixtures. |
| `db_commit` | Database tests requiring real commits and explicit cleanup isolation. |
| `external` | Requires an explicitly enabled external service. |
| `e2e` | End-to-end tests reserved for release validation. |

## Safety Rules

- Never execute `db`, `db_commit`, or `e2e` tests against active development, staging, or production databases, Redis instances, or object stores.
- Database-free checks can be executed safely with:
  ```bash
  cd backend && .venv/bin/pytest -m unit_no_db
  ```

## Structural Notes

- Top-level tier organization follows standard backend testing separation.
- `unit/` is organized into **13 domain subfolders** mirroring `backend/app/` (`auth/`, `core/`, `deepspace/`, `documents/`, `general/`, `ingestion/`, `integrations/`, `local_vector/`, `platform/`, `providers/`, `query/`, `realtime/`, `system/`).
- `integration/` is organized into **9 domain subfolders** (`auth/`, `deepspace/`, `documents/`, `general/`, `ingestion/`, `integrations/`, `providers/`, `query/`, `system/`).
- `api/`, `platform/`, and `support/` are lightweight namespace directories without `__init__.py` (optional hygiene addition).
