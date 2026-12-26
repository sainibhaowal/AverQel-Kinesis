# DeepSpace Chats API Package (`app/deepspace/api/sessions/chats`)

## Overview

`chats/` decomposes the former 4,305-line `chats.py` FastAPI router into 4 focused sub-routers plus `shared.py`, aggregated in `__init__.py` under `prefix="/deepspace/chats"` with exact route parity.

## Module Map

| File | LOC | Responsibility |
| --- | ---: | --- |
| `__init__.py` | 14 | Public façade mounting all sub-routers onto `router`. |
| `shared.py` | 660 | Shared imports, request models, auth/WebSocket helpers, serialization helpers. |
| `conversations.py` | 1,029 | Conversation CRUD, retention, archive/restore, fork, revert, handoff, history, bulk delete. |
| `queue.py` | 882 | Turn queue state/pause/resume/clear/enqueue/edit/steer/retry, approvals, plan & sandbox mode. |
| `turns.py` | 663 | Message edit/delete/versions, streaming chat execution, regenerate, edit-and-regenerate. |
| `features.py` | 1,088 | Visual blocks, `/btw`, memory, projection, event stream, team, goals, jobs, skills, workflows, deliverables. |
