# `organization` API Router Package

Façade package registering all document organization FastAPI routes on the shared `router` (split from `organization.py`). Preserves exact route order and endpoint names.

## Structure

| Module | LOC | Responsibility |
| --- | --- | --- |
| `__init__.py` | 29 | Façade importing `tags_and_folders` and `collections_and_rules` in exact original route order. |
| `shared.py` | 285 | Shared `router`, Pydantic request/response schemas, scope helpers, and classification formatting helpers. |
| `tags_and_folders.py` | 549 | Routes for tags, tag assignments, folders, folder documents, and saved views. |
| `collections_and_rules.py` | 1,072 | Routes for smart collections, classification rules/runs, and automation schedules. |
