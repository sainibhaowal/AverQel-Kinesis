# DeepSpace Sessions (`services/sessions`)

## Overview

`app/deepspace/services/sessions/` owns session event logging, encrypted log storage, format migration, projections, query/search, references, surfaces, export, feedback, titles, replay traces, and content-free session telemetry across 13 modules (6,669 LOC total).

## Logical Tree

```text
app/deepspace/services/sessions/
├── __init__.py
├── README.md
│
├── [Log Storage, Crypto & Migration]
│   ├── session_events.py            # Canonical event recording & sequencing (350 LOC)
│   ├── session_log_crypto.py        # Log encryption/decryption boundary (255 LOC)
│   ├── session_format_migration.py  # Format migration v1→v4 (257 LOC)
│   └── replay_trace.py              # Sanitized local trace replay utility (135 LOC)
│
├── [Query, Projections & References]
│   ├── session_query.py             # Session search & inspection (2,313 LOC)
│   ├── session_projections.py       # Derived read projections (368 LOC)
│   ├── session_surfaces.py          # UI/surface metadata mapping (1,163 LOC)
│   ├── session_reference.py         # Single reference parser/resolver (307 LOC)
│   └── session_references.py        # Multi-reference resolution helpers (213 LOC)
│
└── [Metadata, Export & Telemetry]
    ├── session_titles.py            # Title generation/update helpers (269 LOC)
    ├── session_feedback.py          # Session-level ratings & comments (350 LOC)
    ├── session_export.py            # Export serialization (208 LOC)
    └── session_telemetry.py         # Content-free telemetry reporter (app/main.py) (480 LOC)
```

## Engineering Note

- `session_query.py` (2,313 LOC) and `session_surfaces.py` (1,163 LOC) are the largest modules; if decomposed later, keep their module paths as public façades.
