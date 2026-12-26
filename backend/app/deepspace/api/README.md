# DeepSpace API Routers (`app/deepspace/api`)

## Overview

`app/deepspace/api/` organizes DeepSpace's FastAPI HTTP/SSE routers into **5 cohesive subpackages** (`sessions/`, `workspace/`, `runtime/`, `integrations/`, and `host/`), all mounted from `app/main.py` under `settings.api_prefix`. Only `__init__.py` and `README.md` remain at root.

## Directory Tree

```text
app/deepspace/api/
├── __init__.py
├── README.md
├── sessions/                 # Conversations, events, export, feedback, session query (6)
│   ├── __init__.py
│   ├── README.md
│   ├── chats.py
│   ├── events.py
│   ├── export.py
│   ├── session_export.py
│   ├── session_feedback.py
│   └── session_query.py
├── workspace/                # Workspaces, worktrees, documents, library, artifacts, media, storage (7)
│   ├── __init__.py
│   ├── README.md
│   ├── artifacts.py
│   ├── client_storage.py
│   ├── documents.py
│   ├── library.py
│   ├── media.py
│   ├── workspace.py
│   └── worktrees.py
├── runtime/                  # ACP, Codex, model selection, pairing, sandbox, schedules, SSH hosts (7)
│   ├── __init__.py
│   ├── README.md
│   ├── acp.py
│   ├── codex_runtime.py
│   ├── model_selection.py
│   ├── pairing.py
│   ├── sandbox.py
│   ├── schedules.py
│   └── ssh_hosts.py
├── integrations/             # Browser, plugins, voice, web search, webhooks (5)
│   ├── __init__.py
│   ├── README.md
│   ├── browser.py
│   ├── plugins.py
│   ├── voice.py
│   ├── web_search.py
│   └── webhooks.py
└── host/                     # Host deliverables & desktop routes (existing)
    ├── __init__.py
    ├── deliverables.py
    └── routes.py
```
