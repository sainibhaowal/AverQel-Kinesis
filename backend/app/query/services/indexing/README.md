# Query Indexing & Caching Services (`app/query/services/indexing`)

## Modules

- `edge_vector_index.py` — Persistent Qdrant Edge HNSW shard management and outbox sync.
- `sqlite_vector_index.py` — `sqlite-vec` exact KNN fallback index.
- `dataset_indexing.py` — CSV/TSV Parquet derivative and dataset index profile builder.
- `cache_service.py` — Query-specific Redis cache integration.
- `chunk_cache.py` — Chunk lookup caching helpers.
