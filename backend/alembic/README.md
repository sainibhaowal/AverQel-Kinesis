# Database Migrations (`backend/alembic`)

## Overview

`backend/alembic/` manages relational schema versioning for the AverQel Kinesis backend via Alembic. The full `alembic/` directory and `backend/alembic.ini` are bundled into desktop PyInstaller builds by `backend/averqel-backend.spec`.

## Directory Layout

```text
backend/alembic/
├── env.py            # Alembic runtime environment importing platform model metadata
├── script.py.mako    # Revision script template
└── versions/         # Ordered schema revision scripts (YYYYMMDD_NNNN_<description>.py)
```

## Operational Safety

- Do not run migrations against active development, staging, or production databases without explicit authorization.
- Every new ORM model must be registered in `app/platform/database/model_registry.py` before generating a revision.
- Revisions must maintain compatibility across SQLite (desktop) and PostgreSQL profiles where applicable.
- Never edit or delete already-applied historical revisions.
