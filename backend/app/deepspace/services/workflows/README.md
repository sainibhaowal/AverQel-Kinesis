# DeepSpace Workflows Services (`services/workflows`)

## Overview

`app/deepspace/services/workflows/` organizes multi-step workflow orchestration and the Programmatic Tool Calling (PTC) runtime into **2 cohesive subpackages**. Only `__init__.py` and `README.md` remain at root.

## Directory Tree

```text
app/deepspace/services/workflows/
├── __init__.py
├── README.md
├── orchestration/            # Workflow schema, engine, child coordination, durable jobs
│   ├── __init__.py
│   ├── README.md
│   ├── workflow_children.py
│   ├── workflow_engine.py
│   ├── workflow_jobs.py
│   └── workflow_schema.py
└── ptc/                      # Programmatic Tool Calling (PTC) runtime and sessions
    ├── __init__.py
    ├── README.md
    ├── ptc_runtime.py
    ├── ptc_runtime_node.py
    └── ptc_sessions.py
```

## Safety Notes

- Process containment for PTC subprocess execution integrates with `services/sandbox/native_containment.py`.
- Asynchronous execution tasks are dispatched from `app/deepspace/workers/workflow_tasks.py`.
