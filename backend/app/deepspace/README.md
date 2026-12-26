# DeepSpace Package (`backend/app/deepspace`)

## Overview

`app/deepspace/` implements the DeepSpace agentic workspace runtime (approximately 53% of the backend Python codebase). It provides autonomous multi-turn chat orchestration, tool execution, subagent delegation, agent teams, workflow jobs, sandboxed execution, native process containment, terminal/PTY and SSH runtimes, browser automation, plugin hosting, bundled skills, memory persistence, session event logging, Typert capability introspection, a Python SDK, and a terminal CLI/TUI.

For the numbered DeepSpace engineering manual, see [`backend/docs/deepspace/README.md`](../../docs/deepspace/README.md).

## Directory Layout (L3–L4)

```text
app/deepspace/
├── __init__.py
├── library_filesystem.md            # Reference specification for library filesystem layout
├── universal_tools.md               # Reference specification for universal tool contracts
├── api/                             # FastAPI routers (25+ route modules)
│   ├── host/                        # Host deliverables and local desktop route helpers
│   └── acp, artifacts, browser, chats, client_storage, codex_runtime, documents,
│       events, export, library, media, model_selection, pairing, plugins, sandbox,
│       schedules, session_export, session_feedback, session_query, ssh_hosts,
│       voice, web_search, webhooks, workspace, worktrees
├── cli/                             # Terminal CLI/TUI/headless client (client, headless, main, mini, tui, terminal_render)
├── integrations/                    # Client/Codex proxies and session export service
├── memory/                          # Agent memory persistence and retrieval service
├── models/                          # SQLAlchemy ORM entities (~36 model files)
├── plugins/
│   └── builtin/                     # Built-in plugins (code_metrics, figma) with deepspace-plugin.json manifests
├── repositories/                    # Persistence queries (chat, context_summaries, request_metrics)
├── schemas/                         # Pydantic API contracts (chats)
├── sdk/                             # DeepSpace SDK client, protocol, and server
├── services/                        # Core runtime services & subpackages (see services/README.md)
├── skill_assets/
│   └── office/                      # Bundled Office skill definitions & checklists (docx, pptx, xlsx, export-pdf, recalculate, render)
├── typert/                          # Typed capability introspection, reflection, codegen, resources, streams, and API router
├── utils/                           # Focused utility modules (atomic_write, crypto, codex_patch, workspace_path, timeouts, etc.)
└── workers/                         # Background workers (daemon, library_uploads, local_schedule_dispatch, schedules, subagent_tasks, tasks, workflow_tasks)
```

## Subpackage Responsibilities

| Subpackage | Responsibility |
| --- | --- |
| `api/` | HTTP/SSE endpoints mounted from `app/main.py`. |
| `cli/` | Local CLI, headless mode, and TUI frontends interacting with DeepSpace runtime APIs. |
| `integrations/` | External proxy adapters (`client_proxy`, `codex_proxy`) and export formatting. |
| `memory/` | Scoped agent memory storage and retrieval. |
| `models/` | ORM definitions for conversations, messages, versions, context epochs, plans, goals, subagents, teams, schedules, workflow jobs, workspaces, SSH hosts, and request metrics. |
| `plugins/` | Plugin runtime assets including built-in `code_metrics` and `figma` plugins. |
| `repositories/` | Tenant- and user-scoped data access for chat history, context summaries, and request metrics. |
| `sdk/` | Programmatic SDK protocol, client, and server boundary. |
| `services/` | Execution engine, tool registry, containment, SSH, terminals, storage domains, skills, workflows, and session logging. See [`services/README.md`](services/README.md). |
| `skill_assets/` | Packaged markdown skill bundles and reference checklists shipped with the runtime. |
| `typert/` | Runtime typed capability registry, authorization, descriptors, reflection, codegen, and HTTP/stream routers. |
| `utils/` | Shared low-level helpers (atomic writes, path safety, cryptography, patch parsing, retention, time). |
| `workers/` | In-process local schedule dispatcher and Celery worker tasks for subagents, workflows, schedules, and library uploads. |

## Packaging and Security Invariants

- **`ssh_remote_helper.py`:** Included explicitly as raw source data in `backend/averqel-backend.spec` so frozen builds can transmit it to remote SSH hosts. Do not relocate it without updating the PyInstaller spec and runtime resolver.
- **Native Containment:** Startup registers process containment (`services/native_containment.py`) and shuts it down cleanly in `app/main.py`.
- **Reasoning Privacy:** Provider-private reasoning handling is governed by `services/reasoning_privacy.py`.
