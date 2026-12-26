# AverQel Kinesis Backend

## Overview

The `backend/` workspace implements the standalone local Python API runtime for AverQel Kinesis. It follows a modular-monolith architecture built on FastAPI, SQLAlchemy, Alembic, Celery (optional worker profile), and an embedded local-first execution model packaged via PyInstaller for desktop distribution.

## Architectural Position

```mermaid
flowchart TB
    DESKTOP[Electron Desktop Shell / Frontend] --> API[FastAPI Composition Root: app/main.py]
    API --> CORE[app/core & app/platform]
    API --> DOMAINS[Domain Packages: auth, documents, ingestion, integrations, providers, query, deepspace, system, realtime]
    DOMAINS --> DB[(SQLite / PostgreSQL via Alembic)]
    DOMAINS --> CACHE[(Embedded / External Redis)]
    DOMAINS --> VEC[(Qdrant Edge / sqlite-vec / ONNX Runtime)]
    DOMAINS --> SIDECARS[research-renderer / sandbox-executor / searxng]
```

## Top-Level Directory Map (L1)

| Path | Classification | Responsibility |
| --- | --- | --- |
| `app/` | Source Package | Core FastAPI application, domain packages, API routers, models, repositories, schemas, services, and background workers. |
| `alembic/` | Migrations | Schema migration environment (`env.py`, template, and versioned revisions under `versions/`). |
| `docs/` | Engineering Docs | Numbered manuals for DeepSpace (`docs/deepspace/`), Query (`docs/query/`), Integrations, Platform, and Security. |
| `ops/` | Operations | Reverse proxy and deployment configuration artifacts (Caddy). |
| `research-renderer/` | Sidecar Service | Node.js/Playwright/Squid isolated rendering service for web research. |
| `sandbox-executor/` | Sidecar Service | Isolated Python execution server for sandboxed code execution. |
| `scripts/` | Tooling | Operational scripts grouped by purpose (`benchmarks/`, `database/`, `debug/`, `deepspace/`, `diagnostics/`, `runtime/`, `security/`, `test-support/`). See [`scripts/README.md`](scripts/README.md). |
| `searxng/` | Search Config | Local SearXNG metasearch engine configuration (`settings.yml`). |
| `tests/` | Test Suite | Unit (`unit_no_db`), integration, performance, evaluation, and tool-calling test suites. |

## Top-Level Entry Points and Configuration

| File | Responsibility |
| --- | --- |
| `run_backend.py` | Runtime launcher for the local FastAPI API server (used in both development and PyInstaller frozen builds). |
| `package_backend.py` | Build driver for packaging the backend runtime bundle. |
| `averqel-backend.spec` | PyInstaller specification declaring hidden imports, data assets (`alembic/`, `ssh_remote_helper.py`), native packages, exclusions, and `runtime.json` manifest generation. |
| `alembic.ini` | Alembic configuration targeting `alembic/` migration scripts. |
| `pyproject.toml` | Tooling configuration for Ruff, Black, pytest, coverage, and strict mypy (with explicit module quarantine overrides). |
| `requirements.txt` | Primary runtime dependency specification. |
| `requirements-dev.txt` | Development, linting, typing, and test dependencies. |
| `requirements-build.txt` | Packaging and PyInstaller build dependencies. |
| `uv.lock` | Lockfile metadata for reproducible dependency resolution. |
| `otel-collector-config.yaml` | OpenTelemetry collector configuration for local/staging observability. |

## Ephemeral / Generated Directories

The following directories are build or runtime artifacts and are excluded from version control and architectural documentation:

- `__pycache__/` — Python bytecode cache.
- `.cache/` — Tool caches (`.cache/ruff`, `.cache/mypy`, `.cache/pytest`).
- `.venv` — Virtual environment symlink/directory (`build/desktop-venv`).
- `build/` — PyInstaller and desktop build staging output.
- `dist/` — Packaged backend runtime distribution artifacts.

## Layering and Engineering Standards

- **Domain Ownership:** Each domain under `app/` encapsulates its own API routers, persistence models, repositories, Pydantic schemas, domain services, and background workers where applicable.
- **Composition Root:** `app/main.py` owns application factory construction (`create_app()`), middleware registration, startup/shutdown lifecycle handlers, and router mounting.
- **Database Isolation:** Database-free unit tests run via `pytest -m unit_no_db`. Database-backed tests require an explicitly disposable local environment as documented in [`docs/security/isolated-test-runs.md`](docs/security/isolated-test-runs.md).
- **Packaging Integrity:** Changes that rename, relocate, or dynamically import modules under `app/` must be validated against `averqel-backend.spec`, Alembic metadata discovery (`app/platform/database/model_registry.py`), and `pyproject.toml` mypy overrides.

## Related Documentation

- [`app/README.md`](app/README.md) — Application package map and domain dependency rules.
- [`docs/platform/03-testing.md`](docs/platform/03-testing.md) — Backend testing commands and isolation requirements.
- [`docs/deepspace/README.md`](docs/deepspace/README.md) — DeepSpace engineering manual.
- [`docs/query/README.md`](docs/query/README.md) — Query engineering manual.
