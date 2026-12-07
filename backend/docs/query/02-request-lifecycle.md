# 02. Query request lifecycle

## Use case

Use this chapter to trace one question from the composer to the persisted answer, including new
turns, no-tool fallback, and regeneration.

## Why it matters

Query has both streamed and synchronous paths. The investigation timeline belongs to the streamed
path; a successful synchronous response does not imply that the tool-planner loop ran.

## How it works

### Streamed new turn

1. The Query page submits `POST /queries/stream` with the question, selected retrieval settings,
   conversation identifier, and filters. Attachments are represented by document IDs, not copied
   file bytes.
2. The route checks `queries:run`, validates the tenant and request, applies rate limits, bounds
   `top_k`, and validates attached documents before streaming headers are sent.
3. `QueryService.stream_execute` resolves the collection/document scope and adds authorized
   attachments. It resolves or creates the conversation, persists the user message, and loads the
   permitted conversation history.
4. Query classifies the request, resolves the selected effort profile, selects a chat provider, and
   checks that provider's native tool-calling support.
5. With native tools, Query sends the model the current tool schemas and a routing guide generated
   from those schemas. It does not pre-run document retrieval for this path. The model first creates
   a structured evidence plan (one task for each requested fact or independent part), then searches
   with those task IDs. Query validates the plan shape and requires every later search to name a task.
   It parses and executes tools under the resolved scope, appends bounded results to the planner
   transcript, and repeats until the model completes the task audit or a safety stop applies. Before
   a normal stop, the model must assess every task and enumerate material claims with current-turn
   chunk IDs or authorized tool-result IDs and short quotes. Query verifies that each referenced
   source belongs to this turn and each quote occurs in that source. A failed/incomplete audit
   prompts another planner round. Three consecutive rounds without evidence, retrieval-state, or
   audit progress stop repeated work; the answer is instructed to qualify the missing audit. A
   profile-independent 15-minute deadline and provider/tool timeouts protect the local app from a
   hung run.
   Identical and conservative lexical near-duplicate read-only searches reuse the first result. A
   planner batch containing only
   distinct read-only searches at one effective depth may run concurrently; Query awaits and records
   those results in planner order. Mixed batches and
   calls that read or alter accumulated evidence or retrieval depth remain sequential.
6. If the selected model does not support tools, Query performs one bounded retrieval pass. If a
   tool-capable planner makes no tool call before gathering evidence on a substantive request,
   Query also performs one bounded retrieval pass. Planner request failures are reported separately
   from a successful no-tool decision, and the fallback activity identifies a failed planner retry.
   Small talk does not trigger that no-tool retrieval fallback.
7. Query prepares citations and a retrieval trace, then `AnswerService` streams the cited answer
   using the selected chat provider. The frontend receives answer deltas, lifecycle statuses,
   Query agent events, metadata, trace, completion, or an error event.
8. Query saves the assistant message and metadata: citations, trace, metrics, status history,
   ordered agent events, model/provider identity, output blocks, and follow-up suggestions. A
   regeneration writes a new message version with that turn's metadata.

### Effort profiles and safety stops

Quick, Standard, Adaptive, Deep, and Ultra are effort guidance, not quotas. The selected profile
sets initial retrieval breadth, prompt guidance, and a planner-context compaction target. Every
profile can deepen retrieval to Ultra. The model decides whether to do more rounds, issue multiple
independent searches in parallel, or delegate independent child research. There is no per-profile
maximum for planner rounds, tool calls, parallel search batches, or child tasks.

| Profile | Initial retrieval breadth | Model guidance | Context compaction target |
|---|---|---|---:|
| Quick | Quick | Prefer the shortest path that fully supports the answer. | 8,000 estimated tokens |
| Standard | Standard | Balanced research; deepen or delegate when evidence needs it. | 16,000 estimated tokens |
| Adaptive | Standard | Adjust depth and parallel research as uncertainty changes. | 24,000 estimated tokens |
| Deep | Deep | Carefully cover tasks and compare independent evidence. | 32,000 estimated tokens |
| Ultra | Ultra | Use the most thorough available evidence plan and claim audit. | 64,000 estimated tokens |

The context value is a compaction target, not a tool-call allowance; provider context-window limits
still apply. Search candidate counts, page ranges, payload lengths, and authenticated document scope
remain validated by their own APIs. Child calls remain read-only and cannot recursively delegate.
The local Python executor runs at most 8 child workers at once and queues additional model-requested
children to protect a desktop PC while preserving the requested tasks. Parallel search work is also
subject to the local executor and operating-system/provider capacity; additional eligible searches
queue and are still awaited, not discarded. The global 15-minute
investigation deadline and the three-round no-progress circuit breaker are profile-independent
safety stops; they do not impose a normal fixed count on useful model work. If a stop leaves tasks
unaudited, the final answer is instructed to disclose that gap.

### Synchronous paths

`POST /queries` calls `QueryService.execute` and returns a `QueryResponse`. The `/intelligence/query`
and `/intelligence/batch` compatibility APIs call the same synchronous execution method. This path
uses the query cache when a cache key is eligible, retrieves evidence, synthesizes an answer, and
persists the query and citation records. It does not use the streamed agent timeline as its
execution loop.

### Regeneration and editing

`POST /chats/{conversation_id}/messages/{message_id}/regenerate/stream` reuses the streamed Query
path for an existing assistant message. `edit-and-regenerate/stream` updates the latest user
message version and generates a new answer version. The active message version controls what
conversation history renders; each assistant version preserves its own answer metadata.

### Stream events and frontend

The API emits server-sent events. The frontend `useQueryStream` parses frames and dispatches them
through the Query thread reducer. `QueryAgentTimeline` renders ordered tool and agent activity;
source cards and answer Markdown render in the normal response area. Provider-private reasoning is
not exposed as a Query activity event; safe status summaries and tool progress are.

## What to watch for

- A repeated “Search documents” event is another planner tool call. BM25, vector search, RRF, and
  reranking inside one hybrid call are internal retrieval stages, not separate planner calls. An
  identical or high lexical-overlap search request later in the same mode/depth is shown as reused
  and does not repeat retrieval. Semantic paraphrase avoidance also depends on the plan task IDs and
  model routing guide; the local near-duplicate detector is conservative and is not a semantic
  equivalence proof.
- The plan audit is a completion record, not an independent entailment model. Query validates every
  planned task, in-scope chunk ID, and verbatim quote presence; the planner model judges whether the
  quote supports the claim. Unresolved or partial tasks must be surfaced, and budget exhaustion is
  reported as an incomplete audit in answer instructions and turn metrics.
- Adaptive depth begins with standard candidate breadth, then may use deeper searches only within
  the deep ceiling. This separates initial latency from the classifier's intent guess; it does not
  guarantee that the model chooses the best next tool.
- The planner budget's parallel-call value is a ceiling, not a promise that every batch is concurrent.
  Only batches made entirely of distinct, read-only searches with the same effective depth run in
  parallel. Query keeps stream events and transcript results in planner order. Mixed or stateful calls
  remain sequential so evidence-dependent behavior is preserved.
- If a stream fails after its response starts, the route emits a stream error and schedules a
  failure notification. The UI can keep the prompt retryable.
- Streaming SQLite sessions use a bounded busy timeout and restore the prior value when the stream
  ends; this does not remove all contention from a busy local database.
- Read [the API route inventory](06-api-and-conversations.md) and
  [retrieval stages](03-retrieval-and-grounding.md) for lower-level details.
