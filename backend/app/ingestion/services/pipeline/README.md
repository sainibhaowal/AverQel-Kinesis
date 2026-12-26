# Ingestion Pipeline Services (`app/ingestion/services/pipeline`)

## Modules

- `ingestion_service/` — End-to-end document ingestion pipeline orchestrator façade package (`uploads_and_validation`, `pipeline_execution`, `progress_and_retries`).
- `parser_service.py` — High-level document parsing coordinator.
- `extraction_quality.py` — Extraction quality heuristics and diagnostics.
- `chunking_service.py` — Deterministic text chunking and metadata attachment.
- `embedding_service.py` — Embedding generation via active provider selection.
