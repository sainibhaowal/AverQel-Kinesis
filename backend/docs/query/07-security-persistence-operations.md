# 07. Security, persistence, and operations

## Use case

Use this chapter when changing document scope, tenant isolation, local persistence, provider
credentials, stream events, logging, or troubleshooting a Query run.

## Why it matters

Query sends selected evidence to a chat model and persists answer metadata. Every source ID, provider
call, event, and stored derivative must stay within the authenticated request's boundaries.

## How it works

### Authorization and evidence scope

- Query routes use the authenticated principal and `queries:run` permission where configured.
- Request tenant values are checked against the authenticated tenant.
- Document IDs from filters, collections, attachments, pages, outlines, chunks, and datasets are
  resolved through tenant/user-aware document access rules.
- Retrieval intersects requested IDs with accessible IDs before loading chunks.
- Chunk reads and claim-reference audits accept only chunk IDs retrieved during the current turn.
- Subagents inherit the same tenant/document scope and use bounded read-only tools.
- Query has no shell, arbitrary filesystem, web, or general DeepSpace tool in its RAG registry.

### Persisted data

| Record | Owner | Contents |
|---|---|---|
| Source documents/chunks/embeddings | Documents Hub and Ingestion | Original source metadata, extracted chunks, and embedding records. |
| Local SQLite vector index/outbox | `CanonicalSQLiteVectorIndex` | Rebuildable dimension-specific KNN derivative; canonical embeddings remain authoritative. |
| Conversations/messages/versions | `ChatRepository` | User and assistant turns, active message versions, and assistant metadata. |
| Synchronous query/citation rows | `QueriesRepository` | Query record and citation feedback linkage for the synchronous path. |
| Query table index record | `QueryDatasetIndex` | Source hash, status/progress, schema, and derivative object reference. |
| Dataset Parquet derivative | `StorageService` | Tenant-scoped table derivative linked to source document and hash. |
| Query cache | `QueryCacheService` | Eligible synchronous query result payloads in the shared Redis-backed cache. |

The local desktop app uses its application database/storage layout. On the local SQLite vector path,
retrieval reads canonical Documents Hub rows. Query's table derivative uses the tenant-aware
storage service and a separate index model; see Chapter 05 for its worker/database compatibility
boundary. Local keyword search adds a rebuildable FTS5 derivative over canonical chunk text. Its
ranking query joins back to canonical chunks and documents and reapplies the authenticated scope;
the FTS index itself never grants access. Eligible semantic search uses a rebuildable Qdrant Edge
HNSW derivative over canonical embeddings. SQLite triggers write insert/update/delete changes to an
ordinary outbox; scoped first-use backfill fills the derivative from canonical rows. Tenant,
authorized-document, provider, and model filters constrain vector lookup, while canonical access
checks remain authoritative. Filtered requests unsupported by the adapter and unavailable-index
errors use exact cosine scoring over authorized canonical candidates.

### Provider and event boundaries

Provider selection is handled by shared provider services. Tool results and event payloads are
bounded before they enter the planner transcript or persisted activity metadata. API credentials
remain inside provider invocation metadata and are not intended for UI events, citations, or source
cards. Query activity contains safe status summaries, tool names, requests/results within configured
bounds, and per-stage retrieval summaries; provider-private reasoning is not rendered as Query
activity.

### Trace and failure handling

`TraceCollector` records retrieval stages and safe metadata. Query persists trace, citation, metrics,
status history, and agent event data with streamed assistant messages. Failures after SSE headers
are sent become stream error events and can schedule a user notification. SQLite stream handling
uses a bounded busy timeout and restores the connection setting after completion.

The investigation timeline distinguishes planner support, planner completion, actual tool-call
count, and planner failure reason in persisted metrics. `agenticMode` remains compatible with the
existing native-tools/degraded-retrieval values. A configured embedding/reranker assignment is not
a live provider health check; `embedding_configured` and `reranker_configured` describe effective
model-file/provider assignments, while provider invocation failures are recorded in retrieval
trace metadata. Legacy `*_ready` response keys remain compatible aliases.
Reranking is optional and its absence does not block Query. The event/metadata source is the
persisted message, so the timeline can be replayed after reload.

## What to watch for

- Do not log raw provider credentials, uploaded file bytes, or unrestricted source content.
- A successful model answer does not imply the dataset derivative worker or every configured
  retrieval stage ran; inspect that subsystem's status/trace.
- A reranker/embedding failure should be represented in retrieval metadata and should follow the
  documented fallback for that backend. Do not silently relabel fallback output as a successful
  model stage.
- FTS5 is a rebuildable performance derivative. Keep the canonical chunk table, tenant/document
  filters, and source deletion/quarantine checks authoritative when changing its schema or query.
- The Edge index is a rebuildable derivative and never an authorization source. Preserve tenant and
  authorized-document filters in ANN requests and canonical row reloads before exposing evidence.
- The Edge payload contains vector identity metadata and chunk IDs, not document text. Keep its files
  under the per-user app data directory with restrictive directory permissions.
- Exact fallback paths still scan authorized canonical embedding candidates. The pinned NFCorpus
  report measures one public, full-corpus run; it does not establish performance or recall for a
  user's own corpus, filtered fallback paths, or every workstation. See the
  [benchmark report](../../../benchmarks/results/nfcorpus-full-20261206-real/report.md).
- A busy local SQLite database can produce a visible retryable stream error; the timeout is
  bounded, not infinite.
- For an unexplained response, inspect the persisted `agent_events`, `reasoning_trace`, citation
  metadata, model/provider identity, and per-search pipeline summary. Keep secrets out of shared
  bug reports.
