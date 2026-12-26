# Discovery, Hooks, Skills & Spill Tools (`services/tools/discovery`)

## Overview

`app/deepspace/services/tools/discovery/` groups the 11 tool modules responsible for tool discovery, unified tool dispatch, instructions, references, extensions, hooks, skills, MCP resources, session querying, and output spill reading (3,835 LOC total).

## Architectural Decision: Keep Flat at L5

This subpackage already sits at depth L5 (`app/deepspace/services/tools/discovery/`). Splitting 11 tool files further into L6 folders would create 1–2 file directories without improving modularity.

## Logical Tree

```text
app/deepspace/services/tools/discovery/
├── __init__.py
├── README.md
│
├── [Tool Discovery & Unified Surface]
│   ├── discover.py            # Native tool discovery helpers (101 LOC)
│   ├── runtime_discover.py    # Runtime/dynamic tool discovery (190 LOC)
│   └── unified.py             # Unified tool wrapper & dispatch surface (1,254 LOC)
│
├── [Context, References & Output Spill]
│   ├── instructions.py        # Instruction lookup tools (126 LOC)
│   ├── references.py          # Workspace/session reference lookup tools (185 LOC)
│   ├── session_query.py       # Session log search and inspection tools (352 LOC)
│   └── spill.py               # Bounded spilled-output read tools (347 LOC)
│
└── [Extensibility, Hooks, Skills & MCP]
    ├── extension.py           # Extension management and execution tools (368 LOC)
    ├── hook.py                # Hook inspection/management tools (128 LOC)
    ├── mcp_resource.py        # MCP resource read/list tools (274 LOC)
    └── skill.py               # Skill load/list/resource/validate tools (509 LOC)
```
