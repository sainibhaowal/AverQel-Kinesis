# DeepSpace Skills Services (`services/skills`)

## Overview

`app/deepspace/services/skills/` manages DeepSpace's bundled Office skill assets, skill catalog discovery, registry lifecycle, scoping, validation, packaging, and content-free telemetry across 8 modules (2,425 LOC total).

## Logical Tree

```text
app/deepspace/services/skills/
├── __init__.py
├── README.md
│
├── [Registry, Catalog & Assets]
│   ├── skill_registry.py       # Active registration, lookup & resolution (895 LOC)
│   ├── bundled_skills.py       # Bundled Office asset loader (418 LOC)
│   ├── skill_catalog.py        # Per-turn catalog indexing & injection (325 LOC)
│   ├── skill_bundle.py         # Skill asset bundle parsing/packaging (242 LOC)
│   └── skill_constants.py      # Shared schema & runtime constants (5 LOC)
│
└── [Governance, Validation & Telemetry]
    ├── skill_scope.py          # Workspace & subagent delegation scoping (225 LOC)
    ├── skill_validation.py     # Frontmatter & resource validation (193 LOC)
    └── skill_telemetry.py      # Content-free skill usage telemetry (121 LOC)
```

## Path Invariant

- `bundled_skills.py` resolves `DEFAULT_OFFICE_ASSET_ROOT` via `Path(__file__).resolve().parents[2] / "skill_assets" / "office"`. Moving this module requires updating that parent depth.
