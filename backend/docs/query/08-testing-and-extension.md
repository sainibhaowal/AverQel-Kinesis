# 08. Query testing and extension guide

## Use case

Use this chapter when changing a Query route, prompt, tool schema, retrieval stage, dataset operation,
event field, or frontend rendering surface.

## Why it matters

Query crosses API validation, provider tool calling, canonical document storage, local inference,
SSE, and message persistence. A unit test of one helper does not establish that the full runtime
provider, worker, or desktop database path has been exercised.

## How it works

### Safe focused test selection

Start with database-free backend tests. From the repository root:

```bash
cd backend
pytest -m unit_no_db tests/unit/test_query_rag_tools.py
```

Select adjacent tests according to the changed path:

| Change | Useful focused coverage |
|---|---|
| Tool schema, guide, or dispatcher | `tests/unit/test_query_rag_tools.py` |
| Safe same-round search concurrency | `tests/unit/test_query_rag_tools.py` (same-depth, mixed-call, duplicate, and budget boundaries) |
| Stream events and timeline projection | `tests/unit/test_query_agent_events.py`, Query event tests, and frontend `tests/query/` |
| Canonical SQLite vector index, outbox, retrieval stages/trace | `tests/unit/test_query_sqlite_canonical_retrieval.py` and the retrieval-specific unit tests. |
| Dataset index validation/worker | Query dataset unit/API/integration tests; keep database-backed cases on the documented disposable setup. |
| API auth or conversation persistence | API/integration tests with isolated dependencies; do not use a user's active DB. |
| Frontend Query surfaces | `pnpm --dir frontend exec vitest run <focused-test-files>` |

Read `backend/docs/platform/03-testing.md` and `backend/docs/security/isolated-test-runs.md` before
database-backed or browser end-to-end testing. Never point Query tests at an active local user DB,
Redis, object store, or provider endpoint.

Qdrant Edge filtering, persistence, lifecycle, and end-to-end retrieval tests require the pinned
`qdrant-edge-py` package. The HNSW construction test lowers the indexing threshold only inside its
isolated temporary shard; it verifies graph creation and ranking, not production-scale latency. The
sqlite-vec exact-index integration tests require `sqlite-vec`; if that optional extension is absent,
those cases skip while canonical exact fallback tests still run. These unit tests do not establish
recall or latency on real Documents Hub corpora.

The recorded full NFCorpus benchmark exercises real ingestion and retrieval services, but does not
call a live chat model's planner, authenticated `/queries/stream` route, SSE transport, final answer
generation, or citation entailment. It therefore cannot substitute for isolated API/stream tests or
an answer-quality evaluation. Its exact coverage and result link are documented in
[`09-benchmarking.md`](09-benchmarking.md).

### Extending a Query tool

For a new tool, review and update all of these surfaces together:

1. Add its provider-native schema and bounded argument descriptions in `services/rag_tools.py`.
2. Decide whether it is always available or conditionally exposed by
   `_query_rag_tool_schemas`.
3. Add it to the lead and, if appropriate, `QUERY_RESEARCH_TOOL_NAMES`; update the dynamic routing
   guide so it describes only tools present in that round.
4. Implement execution in the dispatcher with scope checks, validation, bounded output, safe error
   behavior, and trace/event summaries.
5. Update the frontend labels/details if users should see the new operation in the investigation
   timeline.
6. Add tests for normal results, invalid input, unauthorized IDs, unavailable capability, and
   event output as appropriate.
7. Update the relevant numbered chapter and both Query READMEs when the architecture changes.

### Extending retrieval

When adding/changing a retrieval leg, preserve the separate contracts for requested search mode,
actual recorded stages, returned `RetrievedChunk` evidence, and citation construction. Test both
the SQLite canonical retrieval implementation and the generic retrieval implementation when the
change affects shared behavior. Record model/provider/dimension compatibility and fallback metadata;
do not infer the executed stages from the mode label.

### Extending Query persistence or API

Update the Pydantic route contract, auth/tenant checks, database/query repository behavior, stream
protocol if applicable, frontend reducer/history replay, and API route chapter. For new persistent
fields, review local SQLite schema creation/repair and hosted migration behavior separately.

## What to watch for

- `unit_no_db` checks do not prove live provider, Celery worker, object storage, or packaged desktop
  behavior.
- Integration and browser E2E tests require the isolated target rules in the platform/security
  docs.
- Avoid broad frontend formatter commands; use the focused frontend check rules in the root agent
  instructions.
- After a documentation-only change, validate internal Markdown links, Mermaid fences, and
  `git diff --check`; runtime behavior is not implied by those checks.
