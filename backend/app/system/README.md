# System Package (`backend/app/system`)

## Overview

`app/system/` owns platform-level operational capabilities: health probes, runtime capabilities discovery, administration, analytics, usage plans, storage quotas and lifecycle cleanup, user/app feedback, support tickets, notifications (including SMTP), audit logging, break-glass grants, idempotency keys, caching, rate limiting, and OpenTelemetry instrumentation.

## Directory Layout

```text
app/system/
├── __init__.py
├── api/
│   ├── __init__.py
│   ├── admin.py                     # Administrative endpoints
│   ├── analytics.py                 # Usage and platform analytics endpoints
│   ├── app_feedback.py              # In-app feedback thread endpoints
│   ├── capabilities.py              # Feature/runtime capability discovery endpoints
│   ├── dashboard.py                 # Dashboard summary endpoints
│   ├── feedback.py                  # Citation/quality feedback router (mounted at /feedback)
│   ├── health.py                    # Liveness/readiness health checks
│   ├── metrics.py                   # Metrics exposition endpoints
│   ├── notifications.py             # User notification & preference endpoints
│   ├── plans.py                     # Plan/entitlement endpoints
│   ├── storage.py                   # Storage quota and cleanup endpoints
│   └── support.py                   # Support ticket and attachment endpoints
├── models/
│   ├── __init__.py
│   ├── app_feedback.py, app_feedback_message.py
│   ├── audit_log.py, break_glass_grant.py, idempotency_key.py
│   ├── notification_delivery.py, user_notification.py, user_notification_preference.py
│   ├── storage_cleanup.py, storage_lifecycle.py, tenant_storage_allocation.py
│   ├── support_ticket.py, support_ticket_attachment.py, support_ticket_message.py
│   └── usage_record.py
├── repositories/
│   ├── __init__.py
│   ├── audit_logs.py
│   ├── base.py
│   └── idempotency_keys.py
├── schemas/
│   ├── __init__.py
│   ├── app_feedback.py, common.py, errors.py, feedback.py
│   ├── metrics_summary.py, notifications.py, plans.py, support.py
├── services/
│   ├── __init__.py
│   ├── audit_service.py, billing_service.py, btw_service.py
│   ├── cache_service.py, idempotency_service.py, metrics_service.py
│   ├── otel.py                      # OpenTelemetry tracer/SQLAlchemy instrumentation
│   ├── quality_service.py, rate_limit_service.py, smtp_client.py
│   ├── storage_service.py, storage_quota.py
│   ├── storage_lifecycle.py, storage_lifecycle_adapters.py
│   └── user_notifications.py, vitals_service.py
└── workers/
    ├── __init__.py
    ├── tasks_maintenance.py         # Periodic cleanup and maintenance tasks
    ├── tasks_notifications.py       # Outbound notification delivery tasks
    └── tasks_retention.py           # Data retention enforcement tasks
```

## Engineering Rules

- Telemetry spans configured in `services/otel.py` must never record request bodies, credentials, or tenant-sensitive content.
- Administrative and break-glass operations must emit immutable audit records via `services/audit_service.py`.
- Maintenance and retention workers must never run automatically against active environments outside explicit scheduling/configuration.
