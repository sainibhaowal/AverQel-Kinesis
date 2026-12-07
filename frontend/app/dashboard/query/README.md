# Query UI Surfaces

This query frontend renders both streamed and persisted assistant output through one Markdown-first
content path.

## Code ownership

The Query route, answer components, streaming hooks, and thread state live under
`frontend/app/dashboard/query/`. Keep Query-specific UI components in `_components/`; shared dashboard
shell, documents, and authentication code stay in their owning app areas and import Query through
its route-level modules when needed. Query component tests live under `frontend/tests/query/`.

## Primary surfaces

- `message.content`: the canonical Markdown answer body rendered by `MarkdownRenderer`
- `message.blocks`: fallback table/chart/card/diagram payloads rendered only when the same content is not
  already present in Markdown; Query keeps metadata-only legacy cards out of the answer surface and
  promotes cards with explicit sources, actions, images, or metrics
- `message.artifacts` and `message.files`: generated files/artifacts rendered by `ArtifactsPanel`
- `message.agentEvents`: Query-owned ordered investigation timeline rendered by `QueryAgentTimeline`
  (public phase summaries, tool calls/results, child researchers, and the final answer marker)
- `message.statusHistory`: legacy lifecycle entries rendered by `StatusHistoryPanel` only when a
  message has no agent events
- `message.metrics`: model/provider identity, prompt/completion/reasoning token counts, `tokenUsageSource`,
  time-to-first-token, throughput, context limit/used/remaining/usage, duration, and agentic-mode
  values restored with the message. Query shows available response metrics together in one
  horizontally scrollable row below the answer; the activity timeline does not duplicate them.
- `message.agentEvents[].durationMs`: per-step duration persisted with each replayed event
- `message.trace`: analytical reasoning trace rendered by `ReasoningTrace`
- `message.followups`: follow-up suggestions rendered after completion

## Integration rules

- Reducer state in `_lib/query-thread-reducer.ts` is the source of truth for streamed query state.
- The answer body updates from provider `delta` events while the request is active. New provider-
  private reasoning is not streamed or persisted; legacy saved reasoning text is masked at render
  time. The Query agent timeline shows live tool-selection status, actual tool calls/results, and
  child researchers, then replays the same ordered events after a reload. Repetitive planner-cycle
  placeholders are omitted. `QueryAgentTimeline` is the primary activity surface; the older
  `StatusHistoryPanel` is a fallback for messages persisted before agent events existed.
- Tool rows use readable action names. Expand a tool to see separate animated Request and Result
  disclosures, each with a plain-language summary and the bounded payload. Retrieved chunk output
  is rendered as source passage cards; chunk identifiers stay under the nested Technical details
  disclosure. Large inputs and outputs scroll inside capped panels. Expand all opens nested payload
  details; Collapse all closes them.
- Providers without native tool calling produce a visible degraded-retrieval notice instead of a
  silent retrieval answer. The notice is backed by `metrics.agenticMode === "degraded_retrieval"`
  and the persisted degraded timeline event.
- Regeneration and edit-and-regenerate use the same agentic stream as a new turn. The backend writes
  a new assistant-message version, so each version keeps its own ordered timeline and metrics.
  Token counts use provider usage when supplied; otherwise the timeline labels the persisted value
  as an estimate through `metrics.tokenUsageSource`.
- Markdown owns text, headings, lists, tables, math, images, code fences, rich `chart`, `card`,
  `graph`, and `gallery` fences, and Mermaid fences. Structured cards render with safe Markdown,
  source links, metrics, copy, and download actions. A `gantt` or `mmd` fence label is normalized
  to the Mermaid renderer for diagram preview and export.
- Charts use the shared SVG renderer for line, bar, area, scatter, and pie views. Completed charts
  can be edited and recalculated from a safe equation language, downloaded as JSON, and saved as
  revisioned visual-block message versions. In DeepSpace, recalculation keeps the visual selected
  and refreshes the editable JSON source from the same current values; a failed revision save leaves
  the chart editor open for retry. Named multi-series charts support per-series colors, visibility,
  left/right axes, annotations, and interactive legends. A reload rehydrates the latest saved
  revision from message metadata.
- Structured output stays additive and must not duplicate content already rendered from Markdown.
- Explicit `chart` fences are promoted directly by `MarkdownRenderer`; there is no second streaming
  document AST or Markdown parser.
- Files/artifacts remain visible across streaming completion and persisted history replay.
- Status timeline entries are timestamped phase records with stable stage codes such as
  `context`, `retrieval`, `grounding`, `trace`, `synthesis`, and `followups`.
- `graph_json` stays on the interactive `GraphBlock` canvas. It supports node movement/resizing,
  connectors, zoom, grouping, alignment, freehand paths, undo/redo, copy, JSON export, and
  revisioned persistence through the DeepSpace visual-block API. Mermaid stays on the Mermaid
  renderer path and has an in-place source editor plus structured class/UML and Gantt controls.
  The graph canvas supports grouping/alignment and UML node resize; Gantt tasks expose date,
  duration, and dependency controls. These are structured browser editors, not a full general
  purpose Excalidraw-style drawing application. The graph canvas can import/export DeepSpace
  `.draw.json` files; Mermaid source can be downloaded as `.mmd`. These source formats are usable
  inside the chat and do not require opening another editor. `gallery` has field-level title,
  image URL, alt-text, caption, and link editing, plus add/remove/reorder controls. In DeepSpace,
  raster images are copied into private conversation storage for preview and export. Temporary
  copies expire after 30 days unless the user selects **Save image to Library**; they stay hidden
  from the regular Library listing and are removed by scheduled storage cleanup. A missing or
  invalid source shows a fallback without failing the chat. Visual-block revisions update the
  saved chat Markdown immediately and the active note when that origin is available. Editable
  visual artifacts store canonical JSON source as Library file versions and can rehydrate chart,
  card, diagram, and gallery blocks. Older generated binary/media artifacts remain immutable
  snapshots. Visual blocks offer JSON, SVG, PNG, and PDF export. Gallery exports embed owned
  raster images where available; unavailable or over-limit images show an explicit placeholder.
- Retrieval depth is adaptive. The query UI no longer exposes a manual Top K slider; the
  backend chooses retrieval/rerank/answer breadth per query and reports the effective plan
  through status history and reasoning trace metadata.

## Citation previews

Opening a citation uses the authenticated Documents API. PDFs and Office formats supported by the
server renderer use the rendered page endpoint, which invokes LibreOffice for supported Office
files. The viewer also offers the format-aware preview for extracted text, tables, and browser
media. CSV citations use the bounded `/documents/{document_id}/csv-page` endpoint so large tables
load a page of rows at a time instead of transferring the complete file into the browser. When page
rendering fails, the viewer shows an error and keeps any available format preview usable.

## Backend contract

## Canonical visual documents and artifacts

Visual blocks carry a stable `block_id`, `schema_version`, `revision`, source
Markdown/Mermaid, asset references, and bounded history metadata. DeepSpace note
edits address the same block ID through the conversation visual-block endpoint.
The Library `visual-artifacts` endpoint stores editable JSON source as a normal
versioned file, so the existing version list, restore, and export paths apply.
Import remote images through the authenticated Library asset-import endpoint
before PNG or PDF export; the server validates status and MIME type and stores
an owned copy for reliable rendering.

The backend persists and/or streams:

- `agent_events` with `agent_event_schema_version`
- `metrics` and `agentic_mode`
- `status_history`
- `files`
- `output`
- `blocks`
- `reasoning_trace`
- `follow_up_suggestions`

Frontend history replay and live streaming should render the same surfaces from those fields.

Query streams offload synchronous retrieval from the async event loop and expose the investigation
timeline during the request. When the selected chat provider supports native tool calling, Query
passes its bounded read-only RAG tool schemas in the provider request (separate from the system
instruction). The selected model leads the read-only retrieval loop; effort profiles guide initial
retrieval breadth and stopping discipline without per-profile round, tool-call, parallel-search, or
child-agent quotas. Adaptive starts at standard breadth; all profiles can deepen through Ultra.
Progress-based loop protection and the global request deadline stop non-progressing or stuck runs.
The planner
streams tool-call progress through the provider event API. Query does not expose provider-private
reasoning; the UI displays safe planning status and the tool calls/results that Query executes.
Search timeline labels are derived from the executed retrieval tool and its requested mode, so a
semantic, keyword, or hybrid search is visibly identified even when the backend status label is
generic.

Each planner round also receives a routing guide generated from that round's actual tool schemas.
The lead model creates a structured evidence plan before searching, assigns each search to a plan
task, and must audit every task and material factual claim before a normal stop. Query validates
that the audit covers every task and each supporting chunk or authorized non-chunk tool result
belongs to the current turn and contains the quoted text. New evidence invalidates an earlier audit. An incomplete audit triggers a bounded
planner continuation; budget exhaustion is passed to the answer writer as a coverage limitation.
The guide directs ordinary document questions to hybrid search, table questions through schema inspection
and deterministic analysis, and special page/chunk reads only when needed. BM25 and vector-only
searches are follow-ups for exact-term or conceptual misses; standalone reranking is reserved for
combining or focused ranking of retrieved candidates. Query reuses exact or high lexical-overlap
searches in the same mode/depth. Semantic paraphrase avoidance also depends on the plan and model
guidance; it is not a formal equivalence guarantee.

The registry includes `delegate_research`, which can start independent child researchers; each child
has its own model tool loop and tenant-scoped database session, and returns deduplicated
source-linked chunks. `verify_claim_evidence` remains a reference lookup for targeted follow-up.
The required `audit_evidence_plan` enumerates material claims by task and validates current-turn
chunk/tool-result IDs and verbatim quote presence. The model still judges entailment; the audit does not claim
independent proof. Quote text is hidden in streamed and persisted tool-input summaries.
The other scope-locked tools are `list_scope_documents`, `get_document_outline`,
`search_documents`, `search_bm25_keyword`, `search_semantic_vector`, `rerank_candidates`,
`read_retrieved_chunks`, `read_document_pages`, `inspect_dataset_schema`, `analyze_dataset`, and
`set_retrieval_depth`. Inventory, outline, and attached-table work are selected by the model rather
than by a pre-LLM keyword route. The expandable “Query investigation” panel shows elapsed run time,
ordered thinking, tool request/result payloads, child researchers, and the answer-ready step. The
final answer remains separate from the activity disclosure.
Each search row preserves the backend's resolved search-mode label and shows the question searched
under it. Completed search results include actual per-call BM25 and vector candidate counts, rank
fusion, embedding model, reranker model/candidate counts, and any fallback or reranker skip reason.
Hybrid retrieval runs these stages inside one `search_documents` call, so BM25 and reranking are not
separate agent tool-call rows. Identical searches within one turn reuse the first result and are
marked as reused. A batch made entirely of distinct, read-only searches at one effective depth may
run concurrently without a per-profile call cap. Query still emits events and returns results in
planner order; mixed and evidence/depth-dependent tool calls remain sequential. Child researchers
are selected dynamically; the local executor runs at most 8 at once and queues additional tasks.
If native tools are unsupported or capability detection fails, Query emits an explicit degraded
timeline event and uses one bounded scoped retrieval pass; it does not run the planner loop in that
mode. Retrieval depth (`adaptive`, `quick`, `standard`, `deep`, or `ultra`) travels with queued Query
items, and its chunk count remains bounded by server settings.

On local SQLite installs, Query reads authorized chunks and embeddings from the canonical
Documents Hub tables. Keyword search uses a rebuildable FTS5 index over canonical chunk text.
Eligible semantic search uses a persistent Qdrant Edge HNSW shard for each embedding provider,
model, and dimension, filtered by tenant and authorized document. Query reloads and exact-rescores
candidates from canonical rows before fusion and reranking. If Edge is unavailable or filters are
unsupported, Query uses sqlite-vec exact KNN or exact cosine scoring over authorized candidates.
HNSW is approximate; representative corpus recall and latency have not yet been benchmarked. Query
does not depend on a separately populated `local_*` vector mirror, so
documents indexed by the normal ingestion flow are immediately searchable by Query. Retrieval
still applies the authenticated user's document permissions and tenant scope before ranking. The
semantic leg compares only vectors with the active query's provider, model, and dimension; stale
vectors are excluded. Exact canonical scans count incompatible vectors; indexed ANN retrieval
does not scan the corpus for a count and records that count as unknown. In hybrid
mode, a failed embedding request degrades to BM25 evidence rather than failing the whole search.
Semantic mode also falls back to BM25 when embedding fails or no compatible vectors remain, and
marks that fallback as degraded.

When a streamed turn fails after the response begins, Query sends an SSE error event so the
conversation can show a retryable failure instead of leaving the activity panel active. Failure
notifications are persisted asynchronously so a busy local SQLite database cannot hold the stream
open while the notification write waits. Query streaming uses a bounded 30-second SQLite lock wait,
matching the database connection default, and restores the connection's previous setting when the
stream ends. A longer lock can still produce a visible retryable error.

## End-to-end Query architecture

See the numbered [Query engineering manual](../../../../backend/docs/query/README.md) for all API
surfaces, lifecycle details, retrieval behavior, dataset indexing, persistence, security, and
testing. The diagrams below are the same system map and streamed-turn flow used in the backend
Query README.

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
    VALID -->|No, useful evidence work remains| PLAN
    VALID -->|No progress or safety deadline| QUALIFY[Mark coverage unchecked or incomplete]
    VALID -->|Yes| SYNTH[AnswerService synthesis]
    QUALIFY --> SYNTH
    SYNTH --> STREAM[Stream answer, citations, statuses, and tool events]
    STREAM --> UI[Render answer and investigation timeline]
    STREAM --> SAVE[Save assistant message, citations, trace, and event metadata]
    SAVE --> DB[(Application database)]
```

## Composer model, files, and queue

- The model menu searches available chat models, groups matches by provider, and shows each
  provider's local brand mark. Provider groups are keyboard-operable accordion buttons; opening one
  closes the previous group. Selecting a model continues to update the existing chat assignment.
- The paperclip uploads each selected file through the authenticated Documents Hub upload endpoint.
  Up to three files upload at a time. The composer shows waiting, uploading, indexing, ready, or
  failed status for each file and waits for the persisted document and searchable chunks to reach
  the indexed state before allowing the query to send. CSV and TSV attachments also wait for their
  separate Grounded Query table index to reach Ready. Upload tracking stays active while navigating
  between pages in the same open app window or browser tab. The Hub shows the in-progress Query upload there, then
  replaces that temporary row with the saved document and its normal live indexing status when the
  server accepts it. The temporary row is not restored after a full page reload. Upload validation,
  malware scanning, quarantine, extraction, chunking, and embeddings remain owned by the existing
  Documents Hub pipeline.
- A query can attach up to 10 indexed files. The stream request carries their document IDs in
  `filters.attached_document_ids`. The API validates those IDs against the authenticated user's
  accessible, non-quarantined, indexed documents and includes them alongside the normal collection
  or document scope. A file that is inaccessible, quarantined, failed, or not yet indexed cannot be
  used as an attachment; a direct API request with an unindexed attachment is rejected.
- While a query is streaming, submitting another prompt adds it to the page's in-memory queue.
  Queue items keep the query text, attachment IDs, and current retrieval options, and are sent one
  at a time through the existing `/queries/stream` endpoint. The queue holds up to 20 pending
  prompts. Users can pause or resume the queue, remove individual items, clear it, or stop the
  active query. A failed stream pauses the queue and keeps that prompt at the front for an
  explicit retry before later prompts continue. The queue is local to the current browser page
  session; queued prompts are not durable and are cleared when the user starts or switches
  conversations.
- Removing an attachment from the composer only detaches it from that query. The uploaded source
  remains in Documents Hub and follows its existing retention and deletion controls.

## Grounded Query tables

- The composer checks the selected file's SHA-256 against documents already accessible to the signed-in
  user. If a safe, matching Documents Hub file exists, it attaches that document ID and skips a second
  storage upload. The add-existing picker also attaches indexed Documents Hub files directly. Both
  paths preserve the normal tenant and per-user document access checks.
- CSV and TSV tables are accepted up to **25 MiB**, **1,000,000 data rows**, and **256 columns**.
  Indexing runs in the separate `grounded_query_datasets` worker after the existing Documents Hub
  scan and indexing complete. The composer shows the table stage and progress. Invalid or over-limit
  files fail visibly; indexing never silently drops rows. Retrying repeats the validation from the
  stored source file.
- When a question asks for exact table work, such as filtering, sorting, counting, summing, averaging,
  or grouping, the planner selects the `inspect_dataset_schema` and `analyze_dataset` tools. The
  model prepares the operation from the user request and table schema; backend validation then runs
  the supported operation against the complete indexed table. The answer combines the exact result
  with retrieved source context; it does not send the full table to the planning model. Each
  calculation uses every matching row. Displayed row results are capped at 100 per answer.
- Table citations identify the source file, show the matching-row count, and list up to 20 source-row
  examples. Source row 1 is the header. Opening a citation loads a 100-row window and offers direct
  row jumps; requests are capped at 200 rows and 50 columns. Long cell previews are shortened with
  an explicit notice so the full dataset stays out of the browser response.

## Surface boundary

The Query surface is retrieval-first and owns only `/queries/*` and `/chats/*` query history. It must
not be used as a DeepSpace transport or renderer. DeepSpace owns its separate `/deepspace/chats/*`
API, provider-backed productivity stream, history repository, schemas, Markdown renderer, and note
workspace. Do not add `conversation_kind: "deepspace"` to a Query request; DeepSpace requests use
`{ message, conversation_id, thinking_enabled }` on `/deepspace/chats/stream`.

## DeepSpace Web Search

DeepSpace open chat supports an explicit Web toggle. When the toggle is enabled, the backend treats
web access as an explicit search command for that turn. It calls the configured web-search provider
before answering, then uses the returned results as external context for the open-chat response.

The standalone app uses its managed local SearXNG provider by default. It listens on
`http://127.0.0.1:8888`, needs internet access to query public search engines, and does not need a
third-party search API key. The packaged app uses the loopback SearXNG runtime on this computer.
Tavily remains available as an optional provider from Settings -> Providers -> Web with an API key
and the default Tavily API URL `https://api.tavily.com`. Results are fetched server-side, optionally
reranked through the existing reranker provider, and injected into the Open Chat prompt as bounded
context. Raw provider secrets are never streamed or persisted.

Persisted assistant metadata may include a `web_search` object with:

- `enabled`: whether the user allowed web search for the turn
- `used`: whether a web provider was actually called
- `provider`: selected provider type, source, and request id when available
- `answer`: Tavily's synthesized answer summary when returned
- `results`: source titles, URLs, and scores used as context
- `usage`: provider usage metadata returned by Tavily
