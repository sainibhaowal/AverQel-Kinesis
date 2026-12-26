# Subagent Orchestration (`services/subagents/orchestration`)

## Modules

- `agent_team.py` — Multi-agent team coordination and write-scope tracking (2,362 LOC).
- `subagent_runner/` — Subagent turn runner façade package (`shared`, `streaming`, `runner`).
- `subagent_lifecycle.py` — Spawn, status, cancel, and completion lifecycle (901 LOC).
- `subagent_providers.py` — Provider registry initialized at startup in `app/main.py` (536 LOC).
- `subagent_descriptor.py` — Subagent descriptor and configuration metadata (331 LOC).
- `durable_subagent_manager.py` — Durable orchestration and lease management (322 LOC).
- `subagent_cold_resume.py` — Cold-resume state restoration for interrupted runs (290 LOC).
- `subagent_tools.py` — Tool surface allowed for delegated child agents (199 LOC).
- `local_subagent_dispatch.py` — In-process local subagent dispatch (76 LOC).
