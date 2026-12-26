# Documents Package (`backend/app/documents`)

## Overview

`app/documents/` owns the canonical document store, chunks, saved embeddings, collections, smart collections, collection notifications, collection security controls, document classification, automated schedules, webhook delivery security, and multi-stage data deletion lifecycle.

## Directory Layout

```text
app/documents/
├── __init__.py
├── api/
│   ├── __init__.py
│   ├── collection_notifications.py  # Collection notification routes
│   ├── documents.py                 # Document upload, CRUD, versioning, and inspection routes
│   └── organization.py              # Collections, smart collections, and organization routes
├── models/
│   ├── __init__.py
│   ├── chunk_embedding.py           # Vector embedding rows associated with chunks
│   ├── collection.py                # DocumentCollection ORM entity
│   ├── collection_notification.py   # Collection notification records
│   ├── collection_security.py       # Collection security epoch and policy records
│   ├── data_deletion.py             # Deletion request and second-approval audit entities
│   ├── document.py                  # Canonical Document entity
│   ├── document_chunk.py            # Extracted text chunk entity with metadata/FTS
│   └── organization.py              # DocumentSmartCollection and organization entities
├── repositories/
│   ├── __init__.py
│   ├── chunks.py                    # Chunk and embedding persistence queries
│   ├── collection_notifications.py  # Collection notification queries
│   ├── collections.py               # Collection CRUD and membership queries
│   ├── data_deletions.py            # Deletion lifecycle queries
│   └── documents.py                 # Document CRUD and tenant-scoped queries
├── schemas/
│   ├── __init__.py
│   ├── collection.py                # Collection request/response contracts
│   └── documents.py                 # Document request/response contracts
├── services/
│   ├── __init__.py
│   ├── classification_service.py    # Document classification rules and metadata tagging
│   ├── deletion_service.py          # Tenant-safe deletion workflow and second-approval checks
│   ├── pdf_render_service.py        # PDF page rendering utilities
│   ├── schedule_service.py          # Document automation schedule management
│   ├── smart_collection_service.py  # Dynamic rule-based smart collections
│   └── webhook_security.py          # Outbound webhook HMAC/SSRF verification
└── workers/
    ├── __init__.py
    ├── local_schedule_dispatch.py   # In-process desktop schedule dispatcher (started in app/main.py)
    ├── tasks_classification.py      # Background classification task
    └── tasks_webhooks.py            # Background webhook delivery task
```

## Boundaries and Integrations

- **Canonical Source of Truth:** `app/query/` reads authorized documents, chunks, and embeddings from this package rather than maintaining a duplicate store.
- **Ingestion Delegation:** File parsing, OCR, chunking, and embedding generation are executed by `app/ingestion/` and persisted back into canonical models owned here.
- **Compatibility Endpoints:** `app/main.py` also mounts compatibility `GET`/`POST /collections` routes directly referencing `DocumentCollection` and `DocumentSmartCollection`.
