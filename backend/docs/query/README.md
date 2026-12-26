# Query engineering manual

This manual documents the Query feature as it is implemented in this repository. It covers the
browser/desktop interface, authenticated API routes, synchronous and streamed execution, provider
selection, tool routing, retrieval, Documents Hub data, CSV/TSV analysis, persistence, security, and
the developer test surface.

The local Query and Documents Hub benchmark workflow is documented in
[`09-benchmarking.md`](09-benchmarking.md) and implemented under
[`benchmarks/`](../../../benchmarks/README.md).

The API paths below are router-relative. The application mounts them under the configured
`api_prefix` (default `/api/v1`). In the desktop app, Query runs inside the local Python API and
uses the application database; the SQLite retrieval branch reads canonical Documents Hub records.

## Architecture diagrams

### Query feature map

```mermaid
flowchart LR
    USER[User] --> UI[Query page]
    UI --> CHATOPS[Conversation list and history]
    UI --> STREAMOPS[Ask, regenerate, edit and regenerate]
    UI --> ATTACHOPS[Find or attach Documents Hub files]
    UI --> DOCUPLOAD[Upload through Documents Hub]
    UI --> VOICEOPS[Dictate query via microphone]
    UI --> DATAOPS[Prepare, check, preview CSV or TSV]
    UI --> CAPOPS[Read chat model capabilities]
    UI --> FEEDBACK[Submit citation feedback]
    UI --> SYNCAPI[POST /queries]
    CLIENTS[Other API clients] --> INTELLIGENCE[POST /intelligence/query or /batch]
    CHATOPS --> CHATSAPI[/chats routes/]
    STREAMOPS --> STREAMAPI[/queries/stream and /chats regeneration streams/]
    ATTACHOPS --> ATTACHAPI[/queries/attachments routes/]
    VOICEOPS --> VOICEAPI[/queries/voice/transcribe/]
    DATAOPS --> DATAAPI[/queries/datasets routes/]
    CAPOPS --> CAPAPI[/queries/capabilities/chat/]
    FEEDBACK --> FEEDBACKAPI[/queries citation feedback/]
    CHATSAPI --> CHATREPO[ChatRepository]
    STREAMAPI --> GUARD[Authentication, permission, tenant, request validation]
    SYNCAPI --> GUARD
    INTELLIGENCE --> GUARD
    ATTACHAPI --> GUARD
    VOICEAPI --> STT[Shared STT: OpenAI, Gemini, or local Whisper]
    DATAAPI --> GUARD
    CAPAPI --> GUARD
    FEEDBACKAPI --> GUARD
    GUARD --> STREAMSERVICE[QueryService streamed execution]
    GUARD --> SYNCSERVICE[QueryService synchronous execution]
    GUARD --> DOCREPO[Documents Hub access]
    GUARD --> PROVIDERSELECT[Provider selection]
    GUARD --> DATAINDEX[Query dataset index service]
    GUARD --> QUALITY[QualityService]
    STREAMSERVICE --> CHATMODEL[Selected chat model]
    STREAMSERVICE --> RETRIEVAL[Query retrieval]
    SYNCSERVICE --> CACHE[QueryCacheService]
    SYNCSERVICE --> RETRIEVAL
    SYNCSERVICE --> ANSWER[AnswerService]
    INTELLIGENCE --> SYNCSERVICE
    DATAINDEX --> WORKER[Dataset indexing task]
    WORKER --> DERIVATIVE[Parquet derivative and index profile]
    DATAINDEX --> DERIVATIVE
    RETRIEVAL --> CANONICAL[Documents, chunks, saved embeddings]
    DOCREPO --> CANONICAL
    DOCUPLOAD --> INGEST[Scan, extract, OCR, or transcribe, chunk, and embed]
    SOURCES[Built-in zero-broker Sources connectors] --> INGEST
    INGEST --> CANONICAL
    STREAMSERVICE --> CHATREPO
    PROVIDERSELECT --> CHATMODEL
    SYNCSERVICE --> CHATREPO
    SYNCSERVICE --> QUERYREPO[QueriesRepository and citation records]
    QUALITY --> QUERYREPO
    CHATREPO --> DB[Application database]
    QUERYREPO --> DB
    DERIVATIVE --> STORAGE[Tenant-scoped storage service]
    CHATMODEL --> SSE[Stream answer, citations, and investigation events]
    RETRIEVAL --> SSE
    SSE --> UI
    ANSWER --> RESPONSE[Synchronous answer and citations]
    RESPONSE --> UI
```

### One streamed question

```mermaid
flowchart TD
    ASK[Question in Query composer] --> API[POST /queries/stream]
    API --> CHECK[Authenticate and check permission and tenant]
    CHECK --> PREP[Validate request; resolve conversation, document scope, attachments, and filters]
    PREP --> SAVEUSER[Save user message and load conversation history]
    SAVEUSER --> SELECT[Select chat model and effort profile]
    SELECT --> SUPPORT{Native tool calling available?}
    SUPPORT -->|Yes| PLAN[Model planner receives current tool schemas and routing guide]
    SUPPORT -->|No| RETRIEVEONCE[One bounded scoped retrieval pass]
    PLAN --> DECIDE{Planner result}
    DECIDE -->|Tool call| TOOL[Execute tool within authorized scope]
    DECIDE -->|No call, no evidence, substantive question| RETRIEVEONCE
    DECIDE -->|Evidence gathered or small talk| SYNTH[AnswerService synthesis]
    TOOL --> ROUTE{Tool selected}
    ROUTE -->|Search| SEARCH[search_documents or focused BM25/vector search]
    ROUTE -->|Inventory or outline| DOCS[List documents or read outline]
    ROUTE -->|CSV or TSV| TABLE[Inspect schema, then analyze table]
    ROUTE -->|Page or passage context| READ[Read requested page or retrieved chunks]
    ROUTE -->|Independent research| CHILD[Model-selected child researchers]
    SEARCH --> MATCH{Exact section-heading match?}
    MATCH -->|Yes| EVIDENCE[Authorized evidence chunks]
    MATCH -->|No| MODE{Search mode}
    MODE -->|Hybrid| HYBRID[Query vector search and BM25]
    MODE -->|Semantic| VECTOR[Query vector search]
    MODE -->|Keyword| BM25[BM25 search]
    HYBRID --> VECTOR
    HYBRID --> BM25
    VECTOR --> VECINDEX{Eligible local SQLite search?}
    VECINDEX -->|Edge available| EDGE[Qdrant Edge scoped ANN candidates]
    VECINDEX -->|Filters or Edge unavailable| EXACT[sqlite-vec exact KNN or canonical cosine]
    EDGE --> CANONICAL[Reload authorized canonical rows and exact-rescore candidates]
    EXACT --> VECTORCAND[Vector candidates]
    CANONICAL --> VECTORCAND
    VECTORCAND --> RRF[RRF rank fusion for hybrid]
    BM25 --> RRF
    VECTORCAND --> RERANK[Configured reranker, when enabled and available]
    BM25 --> RERANK
    RRF --> RERANK
    RERANK --> EXPAND[Expand and group nearby evidence chunks]
    EXPAND --> EVIDENCE
    DOCS --> RESULT[Bounded tool result and actual retrieval details]
    TABLE --> RESULT
    READ --> RESULT
    CHILD --> RESULT
    EVIDENCE --> RESULT
    RESULT --> PLAN
    RETRIEVEONCE --> EVIDENCE
    EVIDENCE --> SYNTH
    RESULT -->|Planner has enough evidence and stops| SYNTH
    SYNTH --> STREAM[Stream answer, citations, statuses, and tool events]
    STREAM --> UI[Render answer and investigation timeline]
    STREAM --> SAVE[Save assistant message, citations, trace, and event metadata]
    SAVE --> DB[(Application database)]
```

## Chapters

| Chapter | Subject | What it documents |
|---|---|---|
| 01 | [System architecture](01-system-architecture.md) | Component ownership, entry points, shared services, stores, and the desktop SQLite branch. |
| 02 | [Request lifecycle](02-request-lifecycle.md) | Streamed turns, synchronous turns, fallback paths, regeneration, SSE, and message persistence. |
| 03 | [Retrieval and grounding](03-retrieval-and-grounding.md) | Scope, local SQLite and generic retrieval, embeddings, BM25, RRF, reranking, evidence, and citations. |
| 04 | [Tools and agent routing](04-tools-and-agent-routing.md) | Tool contracts, per-round routing guidance, budgets, subagents, and claim-reference checks. |
| 05 | [Documents and datasets](05-documents-and-datasets.md) | Documents Hub hand-off, attachments, CSV/TSV derivatives, table queries, and limits. |
| 06 | [API and conversation lifecycle](06-api-and-conversations.md) | Route inventory, request boundaries, chat history, message versions, and compatibility APIs. |
| 07 | [Security, persistence, and operations](07-security-persistence-operations.md) | Tenant isolation, persisted state, local storage boundaries, observability, and failure handling. |
| 08 | [Testing and extension guide](08-testing-and-extension.md) | Safe test commands and the complete change path for Query tools or retrieval behavior. |

## How to read these diagrams

The first diagram maps the Query feature and its separate HTTP entry points. The second follows one
streamed question. A hybrid search is one tool call containing vector retrieval, BM25, fusion, and
the configured reranker when available; those internal retrieval stages are not separate agent
calls. An exact heading match can return before those stages. Eligible local SQLite vector searches
use a rebuildable per-model/dimension Qdrant Edge HNSW shard with tenant/document filters, then
reload canonical rows and exactly rescore returned candidates. Unsupported filters or an unavailable
Edge shard use sqlite-vec exact KNN and then canonical cosine fallback. The runtime trace records
which engine ran and whether an HNSW index is available; it does not claim that every small/selective
query traversed HNSW. A full pinned NFCorpus run now measures retrieval quality and Edge candidate
recall on a public test corpus; see its [report](../../../benchmarks/results/nfcorpus-full-20261206-real/report.md).
That is not a benchmark of a user's own corpus or of every filtered/fallback path.

The diagram shows the usual local SQLite retrieval branch at a high level. The exact branch is
selected by `local_vector_enabled` and the configured database URL. `SQLiteQueryRetrievalService`
uses canonical Documents Hub chunk and embedding records; other configurations use
`RetrievalService`. Query may run a batch of distinct same-depth search tools concurrently, but
preserves planner order in its streamed events and results. Provider assignments can route
embeddings or reranking through their selected provider implementations.

## Documentation tree

Chapters remain in a flat numbered directory so existing cross-references stay stable. Logically, they group as follows:

```text
backend/docs/query/
├── README.md                              # Manual index, diagrams, and source map
├── 01-system-architecture.md              # Architecture & component boundaries
├── 02-request-lifecycle.md                # Streamed/sync turn lifecycle & SSE
├── 03-retrieval-and-grounding.md          # Hybrid retrieval, BM25, vector, RRF, reranking
├── 04-tools-and-agent-routing.md          # Read-only RAG tools & planner routing
├── 05-documents-and-datasets.md           # Documents Hub hand-off & CSV/TSV datasets
├── 06-api-and-conversations.md            # Routes, history, message versions
├── 07-security-persistence-operations.md  # Tenant isolation, persistence, observability
├── 08-testing-and-extension.md            # Testing & extending Query
└── 09-benchmarking.md                     # Local retrieval & Documents Hub benchmarks
```

## Source map

- Backend routes: `backend/app/query/api/queries.py`, `chats.py`, `intelligence.py`.
- Main orchestrator and deterministic tool executor: `backend/app/query/services/agent/query_service.py`.
- Tool schemas and tool-selection guide: `backend/app/query/services/agent/rag_tools.py`.
- Retrieval modes and reranking: `backend/app/query/services/retrieval/retrieval_service.py`,
  `retrieval/sqlite_retrieval.py`, `indexing/edge_vector_index.py`, `indexing/sqlite_vector_index.py`, and
  `retrieval/reranker_service.py`.
- Query table indexing and task: `backend/app/query/services/indexing/dataset_indexing.py` and
  `backend/app/query/workers/dataset_indexing.py`.
- Frontend route, streaming hook, event protocol, and answer/timeline components:
  `frontend/app/dashboard/query/`.
- User-facing guide: the hosted `/docs/grounded-query` page.
