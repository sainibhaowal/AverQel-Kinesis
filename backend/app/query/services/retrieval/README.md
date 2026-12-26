# Query Retrieval Services (`app/query/services/retrieval`)

## Modules

- `retrieval_service.py` — Hybrid (BM25 + vector + RRF) authorized evidence retrieval.
- `sqlite_retrieval.py` — Canonical SQLite retrieval and exact-rescoring helpers.
- `reranker_service.py` — Configured reranker integration.
- `retrieval_quality.py` — Retrieval quality scoring and diagnostics.
- `snippet_service.py` — Evidence snippet extraction and grouping.
- `query_classifier.py` — Query classification utilities.
