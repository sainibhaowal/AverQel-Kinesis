# Query Agent Services (`app/query/services/agent`)

## Modules

- `query_service.py` — Streamed and synchronous query turn orchestrator.
- `streaming_planner.py` — Native tool-calling planner stream runner.
- `rag_tools.py` — Read-only document/dataset retrieval tool registry and executor.
- `agentic_runtime.py` — Planner budgets, concurrency limits, and safety deadlines.
- `agent_events.py` — Ordered turn-event contract (`turn_start`, `thinking`, `tool_call`, `tool_result`, `agent_start`, `agent_end`, `answer`, `error`).
- `evidence_plan.py` — Structured evidence plan and pre-stop coverage audit helpers.
