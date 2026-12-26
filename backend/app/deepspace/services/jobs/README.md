# DeepSpace Background Jobs (`services/jobs`)

## Overview

`app/deepspace/services/jobs/` manages long-running background shell/command jobs, event ring buffers, output archiving, stream pumping, registries, and serialized view projections across 11 small modules (1,920 LOC total). `__init__.py` (120 LOC) provides the curated public façade.

## Architectural Decision: Keep Flat at L4

At 1,920 LOC across 11 tightly cohesive modules, `jobs/` is already the ideal size to remain flat behind `__init__.py`.

## Logical Tree

```text
app/deepspace/services/jobs/
├── __init__.py               # Public export façade (120 LOC)
├── README.md
│
├── [Types & Configuration]
│   ├── types.py              # Job data types & status contracts (163 LOC)
│   ├── brand.py              # Branded/nominal job types (39 LOC)
│   └── config.py             # Job limits & defaults (30 LOC)
│
├── [Registry & Lifecycle]
│   ├── registry.py           # Abstract/shared job registry contract (218 LOC)
│   ├── local_registry.py     # In-process local job registry (604 LOC)
│   └── events.py             # Lifecycle event helpers (77 LOC)
│
├── [Output Buffering & Archival]
│   ├── ring.py               # Bounded output ring buffer (144 LOC)
│   ├── pump.py               # Stream pump forwarding output to ring/events (103 LOC)
│   └── archive.py            # Completed job log archival (23 LOC)
│
└── [Tools & View Models]
    ├── tools.py              # Tool adapters over jobs registry (288 LOC)
    └── view.py               # Serialized API/UI view projections (111 LOC)
```
