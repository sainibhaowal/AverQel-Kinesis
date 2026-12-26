# Workflow Orchestration (`services/workflows/orchestration`)

## Modules

- `workflow_schema.py` — Workflow definition schema validation and normalization.
- `workflow_engine.py` — Core workflow execution engine and step transitions.
- `workflow_children.py` — Child step/subagent execution coordination and script hooks.
- `workflow_jobs.py` — Durable workflow job state persistence and tracking.
