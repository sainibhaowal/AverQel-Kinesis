# DeepSpace Storage Services (`services/storage`)

## Overview

`app/deepspace/services/storage/` implements the DeepSpace storage hub supporting domain-scoped persistence backed by JSON and SQLite backends.

## Module Layout

| File | Responsibility |
| --- | --- |
| `__init__.py` | Package marker. |
| `storage_domain.py` | Storage domain abstraction, open/close lifecycle, and typed domain APIs. |
| `storage_json.py` | JSON-file storage backend implementation. |
| `storage_sqlite.py` | SQLite storage backend implementation. |
| `storage_runtime.py` | `DeepSpaceStorageRuntime` composition and startup/shutdown coordinator initialized by `app/main.py`. |

## Integration Notes

- Initialized during FastAPI startup (`start_storage_hub`) using `get_averqel_home()`.
- Stores terminal preferences and other lightweight local-first domain state outside the primary relational schema.
