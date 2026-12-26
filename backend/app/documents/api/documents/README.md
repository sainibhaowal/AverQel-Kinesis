# Documents API Package (`app/documents/api/documents`)

## Overview

`documents/` decomposes the former 3,415-line `documents.py` FastAPI router into 4 focused sub-routers plus `shared.py`, aggregated in `__init__.py` under `prefix="/documents"` with exact route parity.

## Module Map

| File | LOC | Responsibility |
| --- | ---: | --- |
| `__init__.py` | 14 | Public façade mounting all sub-routers onto `router`. |
| `shared.py` | 459 | Shared imports, tenant-scope/audit helpers, stream ticket & disposition helpers. |
| `listing_and_content.py` | 770 | Formats, full text, CSV pages, list/duplicates, upload, SSE events, get, view, page render. |
| `sharing_and_webhooks.py` | 1,077 | Webhooks CRUD/deliveries/retry, share links, document shares, comments CRUD. |
| `versions_and_ai.py` | 325 | Document versions/diff/restore, AI actions, quality inspection. |
| `bulk_and_lifecycle.py` | 806 | Bulk resume/retry/reprocess/export/tag/untag/move, observability, status, chunks, delete, reingest. |
