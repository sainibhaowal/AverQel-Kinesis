# Local Vector Package (`backend/app/local_vector`)

## Overview

`app/local_vector/` encapsulates embedded local vector indexing, binary asset management, ONNX Runtime inference helpers, and retrieval integration used by the desktop/local-first backend runtime without requiring an external vector database server.

## Module Layout

| File | Responsibility |
| --- | --- |
| `__init__.py` | Package marker. |
| `binaries.py` | Resolution and verification of local native vector/runtime binaries. |
| `integration.py` | Adapter wiring local vector capabilities into backend retrieval pipelines. |
| `models.py` | Local vector configuration and metadata data structures. |
| `onnx_runtime.py` | ONNX Runtime session loading and execution helpers. |
| `retrieval.py` | Local similarity search and vector scoring primitives. |
| `services.py` | High-level local vector lifecycle management service. |

## Related Components

- `app/query/services/edge_vector_index.py` — Persistent Qdrant Edge HNSW shard management for Query retrieval.
- `app/query/services/sqlite_vector_index.py` — `sqlite-vec` exact KNN fallback path.
