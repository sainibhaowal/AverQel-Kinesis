# DeepSpace Context & Turn Execution (`services/context`)

## Overview

`app/deepspace/services/context/` organizes DeepSpace's 18 context, conversation state, execution scheduling, and safety-guard modules (7,537 LOC total) into **4 cohesive subpackages**. Only `__init__.py` and `README.md` remain at root.

## Directory Tree

```text
app/deepspace/services/context/
├── __init__.py
├── README.md
├── window/                   # Context window budgeting, compaction, caching, epochs, persona, time (6)
│   ├── __init__.py
│   ├── README.md
│   ├── compaction_pipeline.py
│   ├── context_budget.py
│   ├── context_cache.py
│   ├── context_epoch.py
│   ├── deployment_persona.py
│   └── time_context.py
├── conversation/             # Conversation fork, chunk retrieval, and turn snapshots (3)
│   ├── __init__.py
│   ├── README.md
│   ├── conversation_fork.py
│   ├── conversation_retrieval.py
│   └── turn_snapshots.py
├── execution/                # Task loop, turn queue, concurrency limits, batches, claims, run events (6)
│   ├── __init__.py
│   ├── README.md
│   ├── conversation_execution_limiter.py
│   ├── execution_batches.py
│   ├── execution_claims.py
│   ├── run_events.py
│   ├── task_loop.py
│   └── turn_queue.py
└── guards/                   # Loop guard, repeat-tool reminders, and reasoning privacy (3)
    ├── __init__.py
    ├── README.md
    ├── loop_guard.py
    ├── reasoning_privacy.py
    └── repeat_tool_reminder.py
```
