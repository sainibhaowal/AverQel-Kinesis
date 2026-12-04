# Query backend architecture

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
the readable investigation steps. Each event has a stable id and sequence so the live stream and
reloaded history render the same timeline. Tool inputs and outputs are bounded before serialization. The event list and
provider metrics are persisted in
assistant message metadata as `agent_events`, `agent_event_schema_version`, `metrics`, and
`agentic_mode`. Metrics record model/provider identity, prompt/completion/reasoning token counts,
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
