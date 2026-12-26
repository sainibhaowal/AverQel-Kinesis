# DeepSpace Permissions, Hooks & Tool Pipeline (`services/permissions`)

## Overview

`app/deepspace/services/permissions/` implements tool registration, execution pipelines, hooks and hook gates, approvals, permission presets, file/observation policies, native/desktop tool brokers, output collection, tool result storage, and XML tool-call parsing across 15 modules (4,913 LOC total).

## Logical Tree

```text
app/deepspace/services/permissions/
├── __init__.py
├── README.md
│
├── [Permissions, Approvals & Policies]
│   ├── permission_presets.py       # Named permission preset bundles (410 LOC)
│   ├── approvals.py                # Interactive approval request & decision flow (169 LOC)
│   ├── file_permissions.py         # Filesystem read/write permission checks (305 LOC)
│   ├── fs_observation_policy.py    # Read-before-write observation policy (173 LOC)
│   └── agent_instructions.py       # Agent instruction policy helpers (102 LOC)
│
├── [Hooks & Hook Gates]
│   ├── hooks.py                    # Hook manifest loading & execution engine (1,241 LOC)
│   └── hook_gate.py                # Pre/post tool hook gating & audit trail (595 LOC)
│
└── [Tool Pipeline, Brokers & Results]
    ├── tool_registry.py            # Authoritative runtime tool registry (417 LOC)
    ├── tool_pipeline.py            # Tool validation & execution pipeline (405 LOC)
    ├── tool_requirements.py        # Runtime prerequisite & availability checks (176 LOC)
    ├── native_tool_broker.py       # Native tool dispatch broker (186 LOC)
    ├── desktop_tool_bridge.py      # Desktop OS tool bridge (182 LOC)
    ├── output_collector.py         # Bounded tool output collection (162 LOC)
    ├── tool_result_store.py        # Tool result storage helpers (43 LOC)
    └── xml_tool_calls.py           # XML tool-call parsing & salvage (346 LOC)
```

## Security Invariants

- All tool executions must pass `tool_pipeline.py`, `permission_presets.py`, and `hook_gate.py` validation before side effects occur.
- `hooks.py` (1,241 LOC) is the only oversized module; if split later, keep `app.deepspace.services.permissions.hooks` as the public façade.
