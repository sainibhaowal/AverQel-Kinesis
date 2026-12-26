# Core Package (`backend/app/core`)

## Overview

`app/core/` provides cross-cutting runtime primitives consumed across all backend domains and by `backend/run_backend.py`. It contains 14 functional modules (3,725 LOC) with no dependency on business domain packages (`auth`, `documents`, `query`, `deepspace`, `integrations`, `providers`).

## Architectural Decision: Flat Package Layout

`app/core/` intentionally remains a flat package without subdirectories:

- At 14 modules, adding 2–3 file subpackages (e.g., `paths/`, `http/`, `env/`) would introduce unnecessary nesting without improving modularity.
- Core modules have high import fan-out across the codebase (`config.py`: 338 files, `ids.py`: 108 files, `errors.py`: 95 files, `averqel_home.py`: 44 files, `lazy_import.py`: 16 files). Relocating them would create widespread import churn with no runtime benefit.

## Logical Architecture Tree

```text
app/core/
├── __init__.py
├── README.md
│
├── [Configuration & Identity]
│   ├── config.py                  # Pydantic Settings & get_settings() (2,103 LOC)
│   ├── brand.py                   # Product branding constants (12 LOC)
│   └── ids.py                     # Identifier generation & validation (28 LOC)
│
├── [Paths, Proxy & Environment]
│   ├── averqel_home.py            # AverQel home directory resolution (234 LOC)
│   ├── home_paths.py              # Canonical app path derivation (102 LOC)
│   ├── launch_environment.py      # Launch env normalization/sanitization (131 LOC)
│   └── http_proxy.py              # Outbound HTTP proxy policy & restore (210 LOC)
│
├── [HTTP, Errors, Context & Logging]
│   ├── errors.py                  # Exception hierarchy & FastAPI handlers (372 LOC)
│   ├── middleware.py              # RequestContextMiddleware & ASGI hooks (151 LOC)
│   ├── context.py                 # contextvars request/execution context (100 LOC)
│   └── logging.py                 # Structured logging configuration (193 LOC)
│
└── [Runtime Bootstrap Helpers]
    ├── console_output.py          # Safe console stream encoding (run_backend.py) (26 LOC)
    ├── dev_server.py              # Dev server helpers (run_backend.py) (26 LOC)
    └── lazy_import.py             # Deferred optional dependency imports (37 LOC)
```

## Functional Module Map

| Concern | File | LOC | Responsibility |
| --- | --- | --- | --- |
| **Configuration & Identity** | `config.py` | 2,103 | Pydantic `Settings`, environment parsing, defaults (including DeepSpace timeouts), and cached `get_settings()` accessor. |
| | `brand.py` | 12 | Product branding constants and identifiers. |
| | `ids.py` | 28 | Identifier generation and validation utilities. |
| **Paths & Environment** | `averqel_home.py` | 234 | Resolution of the AverQel home directory for desktop/local persistence. |
| | `home_paths.py` | 102 | Canonical path derivation helpers under the application home directory. |
| | `launch_environment.py` | 131 | Launch environment normalization and sanitization for subprocess/desktop execution. |
| | `http_proxy.py` | 210 | Outbound HTTP proxy policy resolution, installation, and shutdown restoration. |
| **HTTP, Errors & Context** | `errors.py` | 372 | Application exception hierarchy and FastAPI exception handler registration (`register_exception_handlers`). |
| | `middleware.py` | 151 | ASGI middleware including `RequestContextMiddleware` (request ID propagation and context). |
| | `context.py` | 100 | Request/execution context variables (`contextvars`). |
| | `logging.py` | 193 | Structured logging configuration (`configure_logging`). |
| **Runtime Bootstrap Helpers** | `console_output.py` | 26 | Safe console stream encoding configuration (consumed by `backend/run_backend.py`). |
| | `dev_server.py` | 26 | Development server helper utilities (consumed by `backend/run_backend.py`). |
| | `lazy_import.py` | 37 | Deferred import helpers for optional heavy dependencies. |

## Engineering Rules

- Modules in `app/core/` must remain free of ORM models, FastAPI routers, and domain-specific business logic.
- Secret values resolved through `config.py` must never be emitted in logs, exception payloads, or telemetry attributes.
- Changes to `home_paths.py`, `averqel_home.py`, `console_output.py`, `dev_server.py`, or `http_proxy.py` affect both local CLI runs and packaged desktop builds.
- Future decomposition should target `config.py` internally (keeping `app.core.config` as the stable public façade) rather than introducing subdirectories around small helpers.
