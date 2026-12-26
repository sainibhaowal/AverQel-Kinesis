# DeepSpace Utilities (`app/deepspace/utils`)

## Overview

`app/deepspace/utils/` provides 17 zero-dependency (stdlib-only), Python 3.11+ compatible utility modules (9,647 LOC total) organized into **5 cohesive subpackages**. `__init__.py` (770 LOC) remains at root as the curated public re-export façade.

## Directory Tree

```text
app/deepspace/utils/
├── __init__.py               # Curated public export façade (770 LOC)
├── README.md
├── fs/                       # Atomic writes, patches, project manifests, workspace paths
│   ├── __init__.py
│   ├── README.md
│   ├── atomic_write.py
│   ├── codex_patch.py
│   ├── project_manifest.py
│   └── workspace_path.py
├── data/                     # Data structures, retention, and value helpers
│   ├── __init__.py
│   ├── README.md
│   ├── chunked_list.py
│   ├── deque.py
│   ├── output_retention.py
│   └── values.py
├── time/                     # Timestamps, durations, and timeout budgets
│   ├── __init__.py
│   ├── README.md
│   ├── time.py
│   └── timeout.py
├── platform/                 # Branded types, languages, safe UUID/crypto, native commands
│   ├── __init__.py
│   ├── README.md
│   ├── brand.py
│   ├── code_language.py
│   ├── crypto.py
│   └── native_command.py
└── plugins/                  # Official bundles, plugin detail, market index
    ├── __init__.py
    ├── README.md
    ├── official_bundles.py
    ├── plugin_detail.py
    └── plugin_market_index.py
```

## Engineering Notes

- Keep modules in `app/deepspace/utils/` free of FastAPI, SQLAlchemy, and network/provider dependencies.
- Update `__init__.py` when adding, renaming, or removing exported symbols.
