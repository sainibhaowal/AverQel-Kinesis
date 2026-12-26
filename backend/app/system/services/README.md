# System Services (`app/system/services`)

## Overview

`app/system/services/` implements 16 platform-level operational services (5,019 LOC total) covering object storage and quotas, observability, security/governance, caching, notifications, and ephemeral side-question helpers.

## Architectural Decision: Flat Package Layout

`app/system/services/` intentionally remains flat:

- 16 modules is an appropriate size for a flat domain service package.
- Core modules are consumed broadly across sibling domains (`storage_service`: 45 files, `storage_quota`: 37, `metrics_service`: 36, `cache_service`: 22, `audit_service`: 18, `rate_limit_service`: 17, `storage_lifecycle`: 16, `user_notifications`: 11).
- Four modules (`storage_service`, `cache_service`, `rate_limit_service`, `storage_quota`) are explicitly listed in `backend/pyproject.toml` `[tool.mypy.overrides]`.

## Logical Architecture Tree

```text
app/system/services/
├── __init__.py
├── README.md
│
├── [Storage & Lifecycle] (2,877 LOC)
│   ├── storage_service.py             # Tenant-scoped object storage abstraction (637 LOC)
│   ├── storage_quota.py               # Tenant storage allocation & quota checks (995 LOC)
│   ├── storage_lifecycle.py           # Cleanup/retention lifecycle orchestrator (797 LOC)
│   └── storage_lifecycle_adapters.py  # Domain-specific cleanup adapters (448 LOC)
│
├── [Observability & Quality] (917 LOC)
│   ├── metrics_service.py             # Metrics collection and aggregation (424 LOC)
│   ├── otel.py                        # OpenTelemetry & SQLAlchemy instrumentation (225 LOC)
│   ├── vitals_service.py              # Runtime vitals diagnostics (137 LOC)
│   └── quality_service.py             # Citation and answer quality tracking (131 LOC)
│
├── [Security, Governance & Traffic] (682 LOC)
│   ├── audit_service.py               # Immutable audit logging (156 LOC)
│   ├── billing_service.py             # Usage/plan metering helpers (53 LOC)
│   ├── idempotency_service.py         # Idempotency key handling (84 LOC)
│   └── rate_limit_service.py          # Request rate-limiting service (389 LOC)
│
└── [Cache, Notifications & Helpers] (543 LOC)
    ├── cache_service.py               # Shared Redis client/cache wrapper (14 LOC)
    ├── user_notifications.py          # In-app notification dispatch & preferences (268 LOC)
    ├── smtp_client.py                 # Outbound SMTP email client (106 LOC)
    └── btw_service.py                 # Ephemeral `/btw` side-question service (155 LOC)
```

## Engineering Invariants

- `otel.py` must never record request bodies, credentials, or sensitive tenant payloads in span attributes.
- Administrative and break-glass actions must emit audit records via `audit_service.py`.
- Storage operations must remain strictly tenant-scoped through `storage_service.py` and `storage_quota.py`.
