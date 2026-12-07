# 05. Documents and table datasets

## Use case

Use this chapter when tracing a Query attachment, changing the Documents Hub hand-off, or changing
CSV/TSV table indexing or analysis.

## Why it matters

Query does not own original file upload, scanning, OCR, extraction, or canonical document chunks.
The table feature adds a separate, source-linked derivative for exact operations over rows.

## How it works

### Documents Hub source path

```mermaid
flowchart LR
    UPLOAD[Direct Upload: PDF, Office, Images, Audio, EPUB, MBOX] --> INGEST[IngestionService]
    SOURCES[Built-in Sources: Web, Git, YouTube, Obsidian, Confluence, Paperless] --> ORCH[ConnectorOrchestrator]
    ORCH --> INGEST
    INGEST --> EXTRACT[ExtractorRouter: OCR, Vision, Whisper STT, EPUB, MBOX]
    EXTRACT --> CANONICAL[Canonical Documents, Chunks, and Embeddings]
    CANONICAL --> QUERY[Query Retrieval and Attachments]
```

1. The Query composer uploads source bytes through the authenticated Documents Hub upload flow; the
   Query dataset `prepare` endpoint never accepts file bytes.
2. Documents Hub validates, scans, quarantines or accepts the file, stores it, and runs its normal
   parsing/OCR/transcription (including PDF, Office, images, audio via `AudioTranscriptionExtractor`,
   EPUB via `EpubExtractor`, and `.mbox` via `MboxExtractor`), chunking, and embedding pipeline.
3. Query can list accessible indexed attachments or resolve a matching accessible source by SHA-256.
4. A query request carries document IDs in `filters.attached_document_ids`. The API validates that
   each attachment belongs to the authenticated tenant/user scope, is not quarantined, and is
   indexed before starting the stream.
5. Retrieval merges authorized attached IDs with the request's collection/document scope and then
   applies the normal document filters.

Detaching a file from a composer removes it from that request; it does not delete the Documents Hub
source. Document retention and deletion remain Documents Hub responsibilities. Documents Hub can
also ingest content from built-in zero-broker **Sources** connectors (`web-crawler`, `git-repo`,
`youtube-transcript`, `obsidian-vault`, `confluence`, `paperless-ngx`) via `ConnectorOrchestrator`
and `IngestionService` (see [built-in sources](../integrations/builtin-sources.md)).

On the local SQLite retrieval path, Query may maintain FTS5 and Qdrant Edge derivatives over
canonical Documents Hub chunks and embeddings. These indexes are rebuildable search accelerators:
source rows, tenant permissions, and document lifecycle state remain authoritative. The Edge
derivative is updated through an outbox and scoped repair/backfill during retrieval; sqlite-vec and
exact cosine remain compatibility fallbacks. See [retrieval and grounding](03-retrieval-and-grounding.md).

### Separate CSV/TSV derivative

The CSV/TSV table index is distinct from text chunks and embeddings:

1. `POST /queries/datasets/{document_id}/prepare` verifies access and table format, creates or
   reuses the index status record, then dispatches `queries.index_dataset`.
2. The worker verifies source scan state and SHA-256, reads the tenant-scoped source through
   `StorageService`, validates the complete CSV/TSV, and creates a Parquet derivative with DuckDB.
3. The index record stores source hash, state/progress, row/column counts, column names/types, and
   derivative bucket/object reference.
4. `GET .../status` reads the index state. `GET .../rows` returns a bounded page of the stored
   derivative. Query's `inspect_dataset_schema` and `analyze_dataset` tools read that derivative.
5. Each use checks that the original document still exists, is accessible/not quarantined, and its
   hash matches the indexed source hash.

The full source is validated before publishing the derivative. Malformed input does not produce a
partially indexed table. A changed source invalidates the derivative until indexing is requested
again.

### Table operation semantics and limits

| Constraint | Current limit/behavior |
|---|---|
| Source CSV/TSV size | 25 MiB maximum. |
| Data rows | 1,000,000 maximum. |
| Columns | 1–256; names must be non-empty and unique ignoring case. |
| Result rows | Up to 100 per analysis operation. |
| Filters | Up to 10 validated filters. |
| Group-by columns | Up to 3. |
| Citation/reference rows | Up to 20 source row numbers retained for a result. |
| Dataset preview rows | Returned in bounded pages, up to 200 rows per `/rows` call. |

Table analysis supports row selection and deterministic aggregates such as count, sum, average,
minimum, maximum, and grouping. Column names and filter operators are validated against the
persisted schema; values are passed as query parameters. The derivative path uses read-only DuckDB
operations, bounded memory/temp settings, and generated temporary file paths.

## What to watch for

- The table index is separate from semantic/BM25 retrieval. A table answer may come from exact
  DuckDB results while explanatory text can also use retrieved document chunks.
- Dataset task/database compatibility is not identical to the SQLite vector retrieval branch.
  `QueryDatasetIndex` currently declares PostgreSQL UUID/JSONB types and the indexing worker issues
  `SET ROLE aks_app`. Verify the configured worker/database path before describing table indexing as
  supported in a local SQLite desktop runtime.
- Indexing dispatch failure marks the table index failed and returns an actionable status; status
  polling can identify stale processing records.
- Cleanup of a replaced or failed derivative is routed through storage cleanup handling. Do not
  delete the original Documents Hub file as table-index cleanup.
- Keep source bytes out of Query request logs and model prompts. The model receives schema and
  bounded operation results, not the file upload payload.
