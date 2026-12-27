# State Management & Streaming Architecture

## Core Principle: Truthful Streamed Evidence

Both DeepSpace and Grounded Query derive visible timelines, tool cards,
approvals, and task plans strictly from real streamed events and persisted
history. UI reducers never fabricate synthetic progress percentages or
placeholder tool steps.

## DeepSpace Thread State (`app/dashboard/deepspace/_lib/`)

The former monolithic `deepspace-thread.ts` is split into cohesive submodules
under `_lib/thread/`, re-exported through the `deepspace-thread.ts` barrel:

| Module                            | Responsibility                                                             |
| --------------------------------- | -------------------------------------------------------------------------- |
| `thread/workspace-files.ts`       | Workspace file normalization and merging                                   |
| `thread/step-timing.ts`           | Timestamps, step duration calculation, failure detection                   |
| `thread/mission-runtime.ts`       | Mission/lane status, compaction state, canvas updates                      |
| `thread/timeline-steps.ts`        | Timeline step upserts, subagent activity timelines, event mapping          |
| `thread/history-normalization.ts` | Thinking extraction, block deduplication, streaming text merge             |
| `thread/diff-stats.ts`            | Line diff computation, streaming/server diff stats, step compaction        |
| `thread/thread-types.ts`          | `DeepSpaceThreadState`, `DeepSpaceThreadAction`, approval/question prompts |
| `thread/history-hydration.ts`     | Metric rehydration, history message conversion, answered question collapse |
| `thread/thread-reducer.ts`        | Core reducer, durable runtime state sync, `deepSpaceThreadReducer`         |

### Durable Replay

An in-flight DeepSpace turn reconnects using the same request ID after refresh
or navigation. History refreshes preserve the detailed local timeline sequence
so completed steps do not collapse into a single thinking block.

## Grounded Query State (`app/dashboard/query/_lib/`)

- `query-thread-reducer.ts` — Main `queryThreadReducer` state transitions
- `query-thread/query-thread-helpers.ts` — Types, initial state, message/version
  normalization, citation/block merging, status history helpers
- `stream-protocol.ts` — Event decoding and typed stream frames
- `chart-parser.ts`, `visual-fences.ts`, `markdown.ts` — Structured fence parsing

## Request Timeouts & Fault Isolation

- Standard API requests, auth requests, and streaming requests apply bounded
  timeouts so stalled calls surface explicit errors rather than hanging.
- Independent workspace panels (history, vitals, workspace files, runtime)
  load independently with inline retry controls.
