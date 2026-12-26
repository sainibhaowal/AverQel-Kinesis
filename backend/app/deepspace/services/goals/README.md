# DeepSpace Goals & Plans (`services/goals`)

## Overview

`app/deepspace/services/goals/` manages goal-driven conversations, plan mode gating, plan persistence, and localized todo formatting across 6 modules (2,640 LOC total).

## Architectural Decision: Keep Flat at L4

At 6 cohesive modules (2,640 LOC total), `goals/` is already clean and appropriately sized to stay flat at L4.

## Logical Tree

```text
app/deepspace/services/goals/
├── __init__.py
├── README.md
│
├── [Goal-Driven Conversations] (1,638 LOC)
│   ├── goal_commands.py        # Goal activation & management command handlers (843 LOC)
│   ├── goal_driver.py          # Autonomous continuation round driver (725 LOC)
│   └── goal_system_prompt.py   # Prompt framing for goal-driven turns (70 LOC)
│
└── [Plans & Todos] (1,001 LOC)
    ├── plan_mode.py            # Plan mode toggle & gating policy (393 LOC)
    ├── plan_store.py           # Plan persistence & retrieval (376 LOC)
    └── todo_localization.py    # Localized todo label formatting (232 LOC)
```
