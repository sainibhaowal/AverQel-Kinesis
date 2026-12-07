# 01. Query system architecture

## Use case

Use this chapter when tracing a Query change across the UI, API, model providers, documents, storage,
or the local desktop runtime. Query is the document-grounded question-answering feature; it is not
the DeepSpace general-purpose tool loop.

## Why it matters

The UI, HTTP routes, orchestration, retrieval, and Documents Hub have separate ownership. Knowing
those boundaries prevents a Query change from creating a second document index, bypassing user
scope, or confusing the streamed UI with the synchronous compatibility API.

## How it works

### Component ownership

| Component | Owner | Responsibility |
|---|---|---|
| Query interface | `frontend/app/dashboard/query/` | Composer, stream hook, thread reducer, answer rendering, citations, and investigation timeline. |
| Query user guide | `frontend/app/documentation/grounded-query/` | User-facing behavior, controls, retrieval modes, and known boundaries. |
| Query HTTP surface | `backend/app/query/api/` | Authenticated query, stream, attachment, dataset, chat, capability, and feedback routes. |
| Orchestrator | `backend/app/query/services/query_service.py` | Scope resolution, provider selection, planning/tool execution, retrieval coordination, synthesis, and persistence. |
| Tool contract | `backend/app/query/services/rag_tools.py` | Model-visible read-only schemas and per-round tool-selection guidance. |
| Documents Hub and Ingestion | `backend/app/documents/`, `backend/app/ingestion/` | Source upload/scanning, extraction, OCR, document chunks, and stored embeddings. |
| Query table index | `backend/app/query/services/dataset_indexing.py` | CSV/TSV validation, Parquet derivative, schema profile, and exact table operations. |
| Shared providers | `backend/app/providers/` | Chat, embedding, and reranker provider selection and invocation. |
| Application storage | `backend/app/platform/`, `backend/app/system/services/storage_service.py` | Database sessions, tenant-aware source and derivative storage, cache client, and metrics. |

### Entry-point groups

All routers are mounted under the configured `api_prefix` from `backend/app/main.py`.

| Route group | Primary use |
|---|---|
| `/queries/stream` | New streamed Query turn. |
| `/queries` | Synchronous Query response. |
| `/queries/capabilities/chat` | Selected chat provider/model reasoning capabilities for the UI. |
| `/queries/attachments`, `/queries/attachments/resolve` | Find accessible indexed Documents Hub files and resolve an existing file by hash. |
| `/queries/datasets/{document_id}/prepare`, `/status`, `/rows` | Request table indexing, inspect index state, and page through table rows. |
| `/queries/{query_id}/citations/{chunk_id}/feedback` | Record feedback for a persisted citation. |
| `/chats/...` | Conversation/history operations and streamed regeneration/edit-and-regeneration. |
| `/intelligence/query`, `/intelligence/batch` | Synchronous compatibility endpoints for one or multiple queries. |

### Shared state and providers

The chat model, embedding model, and reranker are separate selections. The chat model plans tool
calls and synthesizes the final response. The embedding service encodes the query for vector
retrieval. The selected reranker scores retrieved chunks. The model never reads the database or
calls a retrieval backend directly: the Query API validates a model tool call, then Query executes
it using its own repositories and services.

Documents and Ingestion own canonical source files, document metadata, extracted chunks, and saved
chunk embeddings. Query reads those records; it does not duplicate ingestion or make a separate
Query vector mirror authoritative. CSV/TSV table derivatives are a Query-owned secondary index
linked to the original Documents Hub document.

In the desktop SQLite configuration where `local_vector_enabled` is true, `QueryService` chooses
`SQLiteQueryRetrievalService`. That class loads tenant-authorized canonical chunks and saved
embeddings and ranks them in the local retrieval path. For eligible semantic searches, a
rebuildable Qdrant Edge HNSW derivative supplies tenant/document-filtered candidates; canonical
Documents Hub rows remain authoritative, and exact SQLite retrieval remains the fallback when Edge
is unavailable or request filters cannot be represented by the vector index. Other
database/configuration combinations use `RetrievalService` and repository search. The runtime
condition, not the UI, selects this branch.

Within one streamed planner round, only a batch made entirely of distinct, read-only search calls at
the same effective retrieval depth may execute concurrently. Each search opens its own authenticated,
tenant-scoped database session. Query still emits tool events and adds results to the planner
transcript in the model's original call order. Mixed batches and calls that inspect evidence, rerank,
change depth, or otherwise depend on earlier results stay sequential.

## Rich Visual Rendering & Separated Chart Pipeline

Query renders charts, tables, diagrams, search results, and rich widget cards without coupling its
runtime schemas to DeepSpace:

```mermaid
flowchart LR
  QueryBackend["Query Backend\n(structured_response.py, stream_events.py, answer_service.py)"] --> QueryParser["Query Parsers\n(chart-parser.ts, stream-protocol.ts)"]
  QueryParser --> QueryChart["Query ChartBlock\n(bar, line, area, scatter, pie, radar-chart, gauge-chart, stat-row)"]
  QueryChart --> ExtraCharts["Shared ExtraChartVisuals.tsx"]
  QueryTools["Query Tool Outputs\n(web_search, MCP widgets)"] --> QueryActivity["QueryActivityDetails\n(SearchResultsTabs, SharedRichWidgetCard)"]
  QueryMd["Query MarkdownRenderer\n(card / widget fences)"] --> Widgets["Shared RichWidgetCards.tsx"]
```

- **Extended Chart Types**: `StructuredChartResponse`, `StreamChartPayload`, and `ChartBlock.tsx`
  support `radar-chart`, `gauge-chart`, and `stat-row` in addition to `bar`, `line`, `area`,
  `scatter`, and `pie`.
- **Opt-In Web Search UI**: When `web_search_enabled` is toggled on (`Web On/Off` in
  `QueryComposer.tsx`), `web_search` tool results render in `SearchResultsTabs`
  (`All / Web / Images / News`) inside `QueryActivityDetails.tsx`.
- **Shared Widget Cards**: Fenced `card` and `widget` blocks (and matching tool outputs) render
  `email-compose`, `calendar-event`, `weather-card`, `twitter-card`, `pricing-card`,
  `github-stars-button`, `author-tooltip`, `holo-card`, and `raised-button` via
  `RichWidgetCards.tsx`.

## What to watch for

- Keep authentication, permission checks, tenant context, and accessible-document checks in the
  existing API/repository path.
- Keep source ingestion and document lifecycle in Documents Hub. Query table derivatives must
  remain tied to the source document hash and tenant.
- Do not describe `/queries/stream`, `/queries`, and `/intelligence/*` as one execution path. The
  streamed and synchronous APIs use different orchestration methods.
- The dataset model and worker have database/worker-specific implementation details. Chapter 05
  documents the current constraints; do not infer SQLite worker compatibility from the SQLite
  vector-retrieval branch.
- For code ownership details, see [the Query backend README](../../app/query/README.md) and
  [the Query UI README](../../../frontend/app/dashboard/query/README.md).
