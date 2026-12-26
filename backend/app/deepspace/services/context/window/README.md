# Context Window & Compaction (`services/context/window`)

## Modules

- `compaction_pipeline.py` — Multi-stage context compaction pipeline (966 LOC).
- `time_context.py` — Temporal/timezone context injection (208 LOC).
- `deployment_persona.py` — Deployment persona framing (178 LOC).
- `context_budget.py` — Token/character budget thresholds (108 LOC).
- `context_cache.py` — Cached prompt/context segment reuse (90 LOC).
- `context_epoch.py` — Context epoch tracking across compactions (81 LOC).
