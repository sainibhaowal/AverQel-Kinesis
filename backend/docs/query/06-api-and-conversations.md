# 06. Query API and conversation lifecycle

## Use case

Use this chapter when integrating an API client, changing a route, or changing how Query stores,
edits, regenerates, or replays conversation messages.

## Why it matters

The `/queries`, `/intelligence`, and `/chats` routers expose related but different operations.
Keeping them distinct preserves response compatibility and avoids assuming every API call has a
streaming investigation timeline.

## How it works

### Route inventory

All three routers are mounted under `settings.api_prefix`. Query operations require the
`queries:run` permission where declared and use the authenticated context; tenant-bearing requests
are checked against that context.

| Route | Request path |
|---|---|
| `POST /queries/stream` | Authenticated SSE stream for a new turn. Accepts question, retrieval options, conversation, and filters. |
| `POST /queries` | Synchronous Query response through `QueryService.execute`. |
| `GET /queries/capabilities/chat` | Current selected chat provider/model reasoning capabilities. |
| `GET /queries/attachments` | Search accessible, indexed, non-quarantined Documents Hub files. |
| `POST /queries/attachments/resolve` | Resolve an existing accessible source by SHA-256. |
| `POST /queries/datasets/{document_id}/prepare` | Create/retry the Query table index and dispatch its worker. |
| `GET /queries/datasets/{document_id}/status` | Read or repair stale table-index status. |
| `GET /queries/datasets/{document_id}/rows` | Return a bounded table-row window. |
| `POST /queries/{query_id}/citations/{chunk_id}/feedback` | Record citation quality feedback. |
| `POST /queries/voice/transcribe` | Transcribe dictated audio for the Query composer via OpenAI, Gemini, or local Whisper. |
| `POST /intelligence/query` | Synchronous compatibility query. |
| `POST /intelligence/batch` | Run a sequence of synchronous compatibility queries. |
| `GET /chats` and `GET /chats/{conversation_id}/messages` | List conversations and load history. |
| `PATCH`, `DELETE`, and `/bulk-delete` under `/chats` | Rename, delete, or bulk-delete conversations/messages under their route rules. |
| `PATCH /chats/{conversation_id}/messages/{message_id}` | Edit the latest user message as a new message version. |
| `POST .../regenerate/stream` | Regenerate an assistant message as a new version. |
| `POST .../edit-and-regenerate/stream` | Edit the latest user turn and stream a new assistant version. |

### Stream request and response

The request is validated as `QueryRequest`. Filters include document IDs, attached IDs, collection,
created-at bounds, source types, and extraction-coverage bounds. `search_mode`, `retrieval_depth`, `top_k`, conversation ID, `thinking_enabled`, and
`web_search_enabled` (default `false`, opt-in live web search) control the run. `top_k` is checked against server
settings. Attached IDs are validated before the response starts so invalid attachments receive an
ordinary API error rather than an empty stream.

The response is `text/event-stream`. Events include stream start, status, Query agent events, answer
deltas/replacements, metadata, trace, citations/output, error, and completion. The frontend parses
SSE frames, dispatches them through the thread reducer, and replays persisted assistant metadata on
history reload. Exact event payload schemas live in the Query response schemas and frontend stream
protocol; keep those in sync when adding fields.

For streamed planner turns, the execution policy may run a batch of distinct same-depth search tools
concurrently. This does not change the request or SSE schema: Query still emits the tool rows and
returns their results to the model in planner order. Mixed or evidence-dependent calls run in order.
The SQLite vector index is internal storage and introduces no route or payload contract.

### Conversation storage and versions

`ChatRepository` owns conversation and message access. New streamed turns persist a user message
before planning and an assistant message with turn metadata after synthesis. Regeneration stores a
new assistant message version; edit-and-regenerate creates a new user version and then a new
assistant version. The active version is what history serialization returns as the current content.

History/list routes can use the configured storage proxy when a storage connection exists; otherwise
they use the application ChatRepository and database session. The standalone desktop path uses its
local application runtime/storage configuration.

For synchronous `QueryService.execute`, Query records a `QueriesRepository` row and citation rows,
stores eligible results in `QueryCacheService`, and appends the answer to chat history when a
conversation is active. The streamed path persists citations and trace/event data in assistant
message metadata; it is not the same cache/query-row path.

## What to watch for

- Do not use a model-supplied tenant ID as authorization. Resolve tenant and user from
  `AuthContext`, then validate any request tenant against it.
- Preserve route response models and SSE event names. Clients depend on them for validation and
  history replay.
- Keep `top_k`, attachment count, page ranges, dataset rows, and tool arguments bounded.
- Query cache behavior belongs to the synchronous execution path unless a stream-specific cache
  is explicitly added and tested.
- Regeneration must preserve version-local citations, metrics, and agent events.
