# DeepSpace Chat Service (`services/chat_service`)

## Overview

`app/deepspace/services/chat_service/` implements the primary multi-turn agentic chat service (17 Python files, 17,198 LOC total). `__init__.py` (570 LOC) serves as the curated public re-export façade, `core.py` composes the service class, root modules encapsulate cohesive feature concerns, and `turns/` owns the phase-by-phase turn lifecycle.

## Architectural Decision: Keep Flat Behind Façade + `turns/`

`chat_service/` is already cleanly decomposed into concern modules and the `turns/` subpackage. Moving its 9 root concern modules into extra subfolders would add indirection without reducing coupling, and `backend/pyproject.toml` explicitly lists `app.deepspace.services.chat_service` and `app.deepspace.services.chat_service.*`.

## Directory Tree

```text
app/deepspace/services/chat_service/
├── __init__.py                   # Public re-export façade & constants (570 LOC)
├── README.md
├── core.py                       # DeepSpaceChatService composition root (162 LOC)
├── context.py                    # Context assembly & compaction wiring (700 LOC)
├── events.py                     # Stream/session event emission helpers (638 LOC)
├── goals.py                      # Goal-driven turn integration (349 LOC)
├── productivity_tools.py         # Productivity tool helpers & handlers (1,258 LOC)
├── provider.py                   # Provider invocation, streaming & retries (1,163 LOC)
├── tools/                        # Tool surface wiring & execution adapters package (_ToolsMixin)
├── utils.py                      # Shared constants, errors & normalization (1,275 LOC)
├── workspace.py                  # Workspace binding & path helpers (362 LOC)
└── turns/                        # Turn lifecycle phases (8,827 LOC)
    ├── __init__.py               # Turn runner façade (415 LOC)
    ├── prepare.py                # Phase 1: Turn preparation & prompt build (2,244 LOC)
    ├── round.py                  # Phase 2: Single planner/model round (1,344 LOC)
    ├── tool_calls.py             # Phase 3: Tool dispatch & result collection (2,772 LOC)
    ├── tool_call_validation.py   # Tool argument & policy validation (1,000 LOC)
    ├── settle.py                 # Phase 4: Persistence & turn finalization (686 LOC)
    └── replay.py                 # Historical/recovery turn replay (360 LOC)
```

## Turn Lifecycle Flow

```mermaid
flowchart LR
    PREP[turns/prepare.py] --> ROUND[turns/round.py]
    ROUND --> VAL[turns/tool_call_validation.py]
    VAL --> CALLS[turns/tool_calls.py]
    CALLS --> ROUND
    ROUND --> SETTLE[turns/settle.py]
    SETTLE --> REPLAY[turns/replay.py]
```

## Engineering Notes

- `turns/tool_calls/` and `tools/` are decomposed into cohesive façade packages. `turns/prepare.py` (2,244 LOC) remains a single module because `_prepare_turn` is one contiguous orchestration method.
- Both `app.deepspace.services.chat_service` and `app.deepspace.services.chat_service.*` are tracked in `backend/pyproject.toml` `[tool.mypy.overrides]`.
