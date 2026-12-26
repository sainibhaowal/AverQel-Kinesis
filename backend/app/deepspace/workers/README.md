# DeepSpace Workers (`app/deepspace/workers`)

## Overview

`app/deepspace/workers/` contains background worker tasks and in-process desktop schedule dispatchers for DeepSpace.

## Module Layout

| File | Responsibility |
| --- | --- |
| `__init__.py` | Package marker. |
| `daemon.py` | Background worker daemon helpers. |
| `local_schedule_dispatch.py` | In-process desktop schedule dispatcher started/stopped in `app/main.py`. |
| `schedules.py` | Schedule execution logic. |
| `library_uploads.py` | Asynchronous library upload processing tasks. |
| `subagent_tasks.py` | Durable subagent background execution tasks. |
| `workflow_tasks.py` | Workflow job execution tasks. |
| `tasks.py` | General DeepSpace worker task entry points. |
