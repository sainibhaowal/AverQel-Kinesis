# Platform Package (`backend/app/platform`)

## Overview

`app/platform/` encapsulates infrastructure bindings for relational persistence, SQLite desktop compatibility, asynchronous task execution, and embedded Redis support.

## Directory Layout

```text
app/platform/
├── __init__.py
├── embedded_redis.py          # Embedded Redis/fakeredis runtime integration for local mode
├── database/
│   ├── __init__.py
│   ├── base.py                # SQLAlchemy declarative Base metadata
│   ├── model_registry.py      # Central import registry ensuring Alembic sees all ORM models
│   ├── session.py             # Engine creation, SessionLocal factory, and get_db dependency
│   └── sqlite_compat.py       # SQLite schema compatibility, pragmas, and repair helpers
└── worker/
    ├── __init__.py
    └── celery_app.py          # Celery application factory and broker/backend wiring
```

## Responsibilities and Contracts

- **`database/base.py`:** Declares the shared SQLAlchemy metadata inherited by all domain ORM models.
- **`database/model_registry.py`:** Imports all domain models so Alembic autogeneration and table creation operate over a single consistent metadata graph. Any new ORM model must be registered here.
- **`database/session.py`:** Provides `get_engine()` and `get_db()` for request-scoped session lifecycle management.
- **`database/sqlite_compat.py`:** Supports local desktop deployments running on SQLite where PostgreSQL-specific column types or indexes require compatibility handling.
- **`worker/celery_app.py`:** Configures Celery task discovery and serialization for worker/scheduler profiles.
- **`embedded_redis.py`:** Provides local Redis compatibility when running without an external Redis service.

## Engineering Rules

- Do not point tests or automated checks at active development, staging, or production databases or Redis instances.
- Schema changes require corresponding Alembic migrations under `backend/alembic/versions/`.
