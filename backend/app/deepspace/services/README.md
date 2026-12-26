# DeepSpace Services (`backend/app/deepspace/services`)

## Overview

`app/deepspace/services/` is completely organized into **21 cohesive subpackages**. Only `__init__.py` and the PyInstaller-embedded standalone helper `ssh_remote_helper.py` remain directly at root.

## Subpackages (L4)

| Subpackage | Responsibility |
| --- | --- |
| [`chat_service/`](chat_service/README.md) | Primary agentic chat service (`core.py`, `utils.py`, `workspace.py`, and `turns/`). |
| [`context/`](context/README.md) | Agent loop, context budget, compaction, epochs, batching, claims, loop guard, reasoning privacy, turn queue/snapshots (18 modules). |
| [`goals/`](goals/README.md) | Goal-driven commands, driver, system prompt, plan mode, plan store, todo localization (6 modules). |
| [`host/`](host/README.md) | Host desktop integration (`directory_picker/`, `identity/`, `open_in_app/`, `plugin_inventory/`, `telemetry/`, SPA/web server). |
| [`integrations/`](integrations/README.md) | ACP bridge, browser runtime/reader/storage, host access, media gen, model selection, provider circuit, telemetry events, URL reader, voice, web search, webhooks (14 modules). |
| [`jobs/`](jobs/README.md) | Background job registry, event ring buffer, archive, pump, tools, and view models. |
| [`llm/`](llm/README.md) | LLM adapter interface, call config, runtime dispatch, error types, `deepseek/`, `pi_ai/`, `token_meter/`. |
| [`mcp/`](mcp/README.md) | DeepSpace MCP bridge, connection intent, events, result store, and tool broker (5 modules). |
| [`permissions/`](permissions/README.md) | Tool registry/pipeline, hooks, approvals, permission presets, brokers, output collector, XML tool calls (15 modules). |
| [`plugins/`](plugins/README.md) | Extensions, plugin HMR, plugin loader, presets, settings forms, slash commands (6 modules). |
| [`remote/`](remote/README.md) | Machine router, pairing, PTY daemon, PowerShell preamble, SSH, terminals, shell activity (13 modules). |
| [`runtime/`](runtime/README.md) | Runtime invariants, PyInstaller manifest, observability, policy, state store, transitions (6 modules). |
| [`sandbox/`](sandbox/README.md) | Landlock, native containment, process inspector, sandbox backend/executor/mode, subprocess stdio, Windows ACL/job/PTY (13 modules). |
| [`sessions/`](sessions/README.md) | Session events, log crypto, migration, projections, query, references, export, feedback, titles, telemetry, replay trace (13 modules). |
| [`skills/`](skills/README.md) | Bundled Office skill loader, catalog, registry, scope, bundle, telemetry, validation, constants (8 modules). |
| [`storage/`](storage/README.md) | Storage hub domain API, JSON/SQLite backends, and runtime coordinator (4 modules). |
| [`subagents/`](subagents/README.md) | Agent teams, durable subagent manager, lifecycle, cold resume, runner, tools, and external providers (15 modules). |
| [`tools/`](tools/README.md) | Native tool implementations (~50 modules across filesystem, shell, SSH, web, media, workflows, delegation, plans). |
| `util/` | Scope helper (`scope.py`). |
| [`workflows/`](workflows/README.md) | Workflow schema/engine/children/jobs and PTC runtime modules (7 modules). |
| [`workspace/`](workspace/README.md) | Workspaces, files, references, attachments, deliverables, library, LSP, formatter, worktree, type graph, spill (25 modules). |

## Root-Level Files

| File | Responsibility |
| --- | --- |
| `__init__.py` | Package marker. |
| `ssh_remote_helper.py` | Standalone stdlib remote SSH helper explicitly bundled as raw source data in `backend/averqel-backend.spec`. |
