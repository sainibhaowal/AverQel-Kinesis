# DeepSpace Tool Surface (`services/tools`)

## Overview

`app/deepspace/services/tools/` implements the individual native tools exposed to DeepSpace agent turns. All 51 tool modules are organized into **7 cohesive subpackages**. Only `__init__.py` (the public tool registry export façade) and `_base.py` (shared `ToolContext`, result contracts, and base helpers) remain at root.

## Subpackages (L5)

| Subpackage | Modules | Responsibility |
| --- | --- | --- |
| [`fs/`](fs/README.md) | 11 | Filesystem, search, diff, patch, code inspection, analysis, LSP, type graph, git worktree, dependencies. |
| [`runtime/`](runtime/README.md) | 7 | Shell, terminal, SSH, SSH fs/terminal, machine routing, sandbox execution. |
| [`execution/`](execution/README.md) | 6 | Background jobs, job output, workflows, PTC, schedules, management. |
| [`coordination/`](coordination/README.md) | 8 | Delegation, agent teams, plans, todos, goals, Ralph loop, ask_user, compaction. |
| [`web_os/`](web_os/README.md) | 4 | Web search/fetch, browser automation, computer use, desktop OS tools. |
| [`media/`](media/README.md) | 4 | Image read, media generation, Office documents, presentations. |
| [`discovery/`](discovery/README.md) | 11 | Tool discovery, runtime discover, references, instructions, extensions, hooks, MCP resources, skills, session query, spill, unified tools. |

## Root-Level Files

| File | Responsibility |
| --- | --- |
| `__init__.py` | Curated public façade exporting all registered tool collections. |
| `_base.py` | Shared `ToolContext`, schemas, and result helper primitives consumed across all tool subpackages. |

## Security Notes

- Every tool execution must pass workspace root, permission preset, and hook-gate validation before side effects occur.
- Output truncation and spilling to disk must go through `discovery/spill.py` to avoid unbounded model context growth.
