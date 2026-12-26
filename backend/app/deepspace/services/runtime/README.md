# DeepSpace Runtime Services (`services/runtime`)

## Overview

`app/deepspace/services/runtime/` implements runtime invariants, packaging manifests, observability hooks, execution policy enforcement, state persistence, and transition guards across 6 modules (2,608 LOC total).

## Logical Tree

```text
app/deepspace/services/runtime/
├── __init__.py
├── README.md
│
├── [Policy, Invariants & Transitions]
│   ├── runtime_policy.py          # Execution policy decisions & safety checks (468 LOC)
│   ├── runtime_invariants.py      # Runtime invariant registry & checks (510 LOC)
│   └── runtime_transitions.py     # Validated state-machine transitions (61 LOC)
│
└── [State, Manifest & Observability]
    ├── runtime_store.py           # Runtime state persistence (825 LOC)
    ├── runtime_manifest.py        # PyInstaller manifest (averqel-backend.spec) (514 LOC)
    └── runtime_observability.py   # Runtime metrics & observability adapters (229 LOC)
```

## Packaging Note

- `runtime_manifest.py` is imported directly from `backend/averqel-backend.spec`.
