# Query backend architecture

For the numbered engineering manual, see [`backend/docs/query/README.md`](../../docs/query/README.md).

For reproducible local retrieval and Documents Hub evaluation, see the
[benchmark suite](../../../benchmarks/README.md) and the
[Query benchmarking guide](../../docs/query/09-benchmarking.md).

## End-to-end architecture

### Query feature map

```mermaid
flowchart LR
    USER[User] --> UI[Query page]
    UI --> CHATOPS[Conversation list and history]
    UI --> STREAMOPS[Ask, regenerate, edit and regenerate]
    UI --> ATTACHOPS[Find or attach Documents Hub files]
    UI --> DOCUPLOAD[Upload through Documents Hub]
    UI --> DATAOPS[Prepare, check, preview CSV or TSV]
    UI --> CAPOPS[Read chat model capabilities]
    UI --> FEEDBACK[Submit citation feedback]
    UI --> SYNCAPI[POST /queries]
    CLIENTS[Other API clients] --> INTELLIGENCE[POST /intelligence/query or /batch]
    CHATOPS --> CHATSAPI[/chats routes/]
    STREAMOPS --> STREAMAPI[/queries/stream and /chats regeneration streams/]
    ATTACHOPS --> ATTACHAPI[/queries/attachments routes/]
    DATAOPS --> DATAAPI[/queries/datasets routes/]
    CAPOPS --> CAPAPI[/queries/capabilities/chat/]
    FEEDBACK --> FEEDBACKAPI[/queries citation feedback/]
    CHATSAPI --> CHATREPO[ChatRepository]
    STREAMAPI --> GUARD[Authentication, permission, tenant, request validation]
    SYNCAPI --> GUARD
    INTELLIGENCE --> GUARD
    ATTACHAPI --> GUARD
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
    DOCUPLOAD --> INGEST[Scan, extract or OCR, chunk, and embed]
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
    DECIDE -->|Create plan| CHECKLIST[Validate task checklist]
    CHECKLIST --> PLAN
    DECIDE -->|Tool call| TOOL[Validate task ID and execute within authorized scope]
    DECIDE -->|No call, no evidence, substantive question| PLANNER_FALLBACK[Run bounded retrieval and feed evidence to planner]
    DECIDE -->|Planner stops| AUDIT[Audit every task and material claim]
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
    RETRIEVEONCE --> NO_NATIVE_ANSWER[AnswerService synthesis with bounded evidence]
    PLANNER_FALLBACK --> PLAN
    AUDIT --> VALID{All tasks assessed and source quotes valid?}
    VALID -->|No, more useful evidence work| PLAN
    VALID -->|No progress or safety deadline| QUALIFY[Mark coverage unchecked or incomplete]
    VALID -->|Yes| SYNTH[AnswerService synthesis]
    QUALIFY --> SYNTH
    SYNTH --> STREAM[Stream answer, citations, statuses, and tool events]
    STREAM --> UI[Render answer and investigation timeline]
    STREAM --> SAVE[Save assistant message, citations, trace, and event metadata]
    SAVE --> DB[(Application database)]
```

Eligible local semantic retrieval uses persistent Qdrant Edge HNSW shards keyed by provider, model,
and embedding dimension. Tenant/document filters run inside the embedded index; results are
reloaded and exactly rescored against canonical SQLite embeddings before fusion and reranking. An
SQLite outbox keeps the derivative current, and scoped backfill repairs missing documents. If Edge
is unavailable or filters are unsupported, Query falls back to sqlite-vec exact KNN and then
canonical exact cosine. Small/selective searches may still use exact scoring inside Edge. HNSW
recall and corpus-scale latency have not yet been benchmarked against representative Documents Hub
data.

Trace metadata includes a stale-vector count only when canonical exact retrieval scans authorized
embeddings. Indexed retrieval filters by the active provider, model, and dimension without a full
counting scan; it reports `stale_embedding_count: null` and
`stale_embedding_count_scope: "not_counted_by_index"`. This is an unknown count, not zero; stale
vectors are still excluded from semantic candidates.

Query owns its API routers, schemas, models, repositories, services, and workers in this package.
The API router is registered from the application composition root in `app/main.py`.

Document ingestion and canonical document/chunk storage remain in the Documents and Ingestion
packages. Query uses those shared services to retrieve authorized evidence; it does not own a second
copy of document processing. Provider selection, authentication, database sessions, Redis client
construction, and process-wide metrics also remain shared infrastructure. Query-specific cache
behavior belongs in `services/cache_service.py` and uses the shared Redis client.

The frontend counterpart is `frontend/app/dashboard/query/`. Feature-owned answer components live in
that route's `_components/` directory, while the dashboard shell and Documents Hub remain in their
own application areas.

## Agentic runtime

Query is an LLM-led, read-only retrieval agent. It does not reuse DeepSpace's chat loop, prompts,
event log, renderer, or persistence. The streaming turn runs in `services/query_service.py`:

1. Resolve the authenticated document scope and conversation.
2. Stream one planner round through `services/streaming_planner.py`. Safe live status and actual
   tool-call events arrive as they occur. New Query runs do not stream or persist provider-private
   reasoning; the frontend masks any legacy reasoning text when rendering saved activity and omits
   repetitive generic planner rows.
3. Execute each selected tool from `services/rag_tools.py` deterministically under tenant scope.
4. Return the bounded tool result to the model and repeat until the model stops or a budget in
   `services/agentic_runtime.py` is reached.
5. Stream the final synthesis over the collected evidence.

`services/agent_events.py` owns the ordered turn-event contract (`turn_start`, `thinking`,
`tool_call`, `tool_result`, `agent_start`, `agent_end`, `answer`, `error`). New thinking-kind events
contain only safe phase summaries; raw provider reasoning is filtered before streaming or
persistence. The Query UI presents planner activity as a live status and keeps actual tool calls as
the readable investigation steps. Search events retain the resolved retrieval-mode label and
include a safe per-call summary of BM25/vector candidates, fusion, embedding model, reranker
application, and fallback state; they never include provider credentials. A hybrid search is one
model tool call containing multiple retrieval stages. Identical read-only searches are reused
within a turn; high lexical-overlap searches in the same mode/depth can also reuse prior results.
This lexical detector is conservative; semantic paraphrase avoidance also depends on the plan and
model guidance. A full batch of distinct read-only searches at one effective depth may run
concurrently without a per-profile call ceiling; Query still emits events and returns results in
planner order. Child count and planner rounds are model-selected. The local executor runs at most 8
child workers at once and queues additional tasks. A profile-independent 15-minute investigation
deadline and three-round no-progress guard stop stuck work. Mixed calls and evidence/depth-dependent
tools stay sequential. Each event has a
stable id and sequence so the live stream and
reloaded history render the same timeline. Tool inputs and outputs are bounded before serialization. The event list and
provider metrics are persisted in
assistant message metadata as `agent_events`, `agent_event_schema_version`, `metrics`, and
`agentic_mode`. Metrics record provider tool support, planner completion/failure, actual planner
tool-call count and safe failure reason, plus model/provider identity, prompt/completion/reasoning token counts,
time to first token, tokens per second, total duration, context limit/used/remaining/usage, and a
`tokenUsageSource` marker. Provider-reported usage is used when the planner or synthesis stream
supplies it; otherwise Query records an explicit estimate rather than presenting it as exact.
Every event also persists its own `duration_ms`.

The same agentic stream serves new turns, regeneration, and edit-and-regenerate. A regenerated turn
writes a new version of the existing assistant message, so switching versions replays that turn's
own ordered events and metrics rather than an older deterministic retrieval trace.

The Query tool registry is document-only: inventory, outline, hybrid/BM25/semantic search,
reranking, chunk/page reads, dataset schema and analysis, claim-reference verification, and bounded
research subagents. It has no shell, git, web, workspace, job, or DeepSpace tools.

Native tool calling is required for the planner loop. If the selected provider cannot accept tools,
Query emits one explicit `degraded_retrieval` timeline event and answers from a single bounded
scoped retrieval pass; it never presents that fallback as an agentic investigation.

Document inventory and outline questions are answered by the `list_scope_documents` and
`get_document_outline` tools. Attached tables are handled by `inspect_dataset_schema` and
`analyze_dataset`. The streaming chat path does not run a keyword router, precomputed inventory
answer, precomputed outline answer, or precomputed dataset operation before the model sees the
question. The non-streaming `/intelligence` REST path retains its compatibility pipeline and is
separate from the agentic chat stream.

Before each planner call, Query builds a routing guide from the tools actually supplied in that
round. The lead model first creates a structured evidence plan; later searches must include a valid
plan task ID. Before a normal stop, the planner must enumerate material claims, assess every task,
and supply current-turn chunk IDs (or authorized tool-result IDs for inventory/table results) plus
exact short quotes. Query checks task coverage, reference scope, and quote presence, retries an
incomplete audit while progress continues, and passes unresolved tasks or safety-stop outcomes to
answer synthesis as explicit coverage limits. This audit does not independently
prove entailment: the model still judges whether source text supports the claim. If the model does
not create a plan, Query records a one-task fallback rather than pretending it decomposed a compound
question. Adaptive depth starts at standard retrieval breadth and can deepen through Ultra; intent
classification does not cap effort.

Before each planner call, Query builds a routing guide from the tools actually supplied in that
round. Document questions start with hybrid `search_documents`; inventory and outline requests use
their dedicated tools; CSV/TSV questions inspect the schema before deterministic table analysis;
page reads require a page-specific request; and full chunk reads are reserved for missing context.
BM25 and semantic-only searches are targeted follow-ups for exact-term or conceptual misses. The
standalone reranker is for combining or focused re-ranking of retrieved candidates, because hybrid
search applies the configured reranker when available. The guide also tells the model to avoid
repeating an unchanged search or issuing paraphrase duplicates, and to report evidence gaps. Subagents receive table tools when available,
but do not receive delegation or retrieval-depth controls. Tool schemas are the runtime authority,
and deterministic scope checks still run when each call executes; model guidance cannot guarantee
that every answer is correct.
