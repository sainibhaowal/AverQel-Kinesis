# DeepSpace ORM Models (`app/deepspace/models`)

## Overview

`app/deepspace/models/` defines DeepSpace's 35 SQLAlchemy ORM entities organized into **5 cohesive subpackages**. `__init__.py` re-exports core entities and `app/platform/database/model_registry.py` registers all tables for Alembic metadata discovery.

## Directory Tree

```text
app/deepspace/models/
├── __init__.py               # Public ORM re-export façade
├── README.md
├── conversations/            # Conversations, messages, events, epochs, queues (10)
│   ├── __init__.py
│   ├── README.md
│   ├── context_epoch.py
│   ├── conversation.py
│   ├── conversation_context_summary.py
│   ├── conversation_retrieval_chunk.py
│   ├── message.py
│   ├── message_version.py
│   ├── queue_control.py
│   ├── queued_turn.py
│   ├── session_event.py
│   └── session_title.py
├── memory/                   # Agent memory, preferences, runtime events, activity, metrics (5)
│   ├── __init__.py
│   ├── README.md
│   ├── agent_activity.py
│   ├── agent_memory.py
│   ├── agent_memory_preferences.py
│   ├── agent_runtime.py
│   └── request_metric.py
├── planning/                 # Goals, plans, todos, teams, subagents, snapshots, research (7)
│   ├── __init__.py
│   ├── README.md
│   ├── agent_team.py
│   ├── agent_todo.py
│   ├── goal.py
│   ├── mission_snapshot.py
│   ├── plan.py
│   ├── research.py
│   └── subagent.py
├── workspace/                # Workspaces, files, versions, folders, library, artifacts (7)
│   ├── __init__.py
│   ├── README.md
│   ├── artifact_job.py
│   ├── library_upload.py
│   ├── media_artifact.py
│   ├── workspace_file.py
│   ├── workspace_file_version.py
│   ├── workspace_folder.py
│   └── workspace_registry.py
└── automation/               # Schedules, workflow jobs, presets, SSH hosts (6)
    ├── __init__.py
    ├── README.md
    ├── custom_preset.py
    ├── preset_enablement.py
    ├── schedule.py
    ├── schedule_run.py
    ├── ssh_host.py
    └── workflow_job.py
```
