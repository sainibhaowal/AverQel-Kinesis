# DeepSpace Typert (`app/deepspace/typert`)

## Overview

`app/deepspace/typert/` implements DeepSpace's runtime typed capability system (20 modules, 7,546 LOC total) organized into **4 balanced subpackages** (5 modules each). `__init__.py` (344 LOC) remains at root as the curated public façade.

## Directory Tree

```text
app/deepspace/typert/
├── __init__.py               # Curated public export façade (344 LOC)
├── README.md
├── transport/                # FastAPI routers, service lifecycle, bridge, remote, streams
│   ├── __init__.py
│   ├── README.md
│   ├── api.py
│   ├── bridge.py
│   ├── remote.py
│   ├── service.py
│   └── streams.py
├── registry/                 # Capability registry, loader, decorators, descriptors, owned
│   ├── __init__.py
│   ├── README.md
│   ├── decorators.py
│   ├── descriptors.py
│   ├── loader.py
│   ├── owned.py
│   └── registry.py
├── typing/                   # Reflection, schema, codecs, codegen, JSON values
│   ├── __init__.py
│   ├── README.md
│   ├── codecs.py
│   ├── codegen.py
│   ├── json_value.py
│   ├── reflection.py
│   └── schema.py
└── runtime/                  # Invocation, principal, resources, authorization, errors
    ├── __init__.py
    ├── README.md
    ├── errors.py
    ├── invocation.py
    ├── principal.py
    ├── resource_authorization.py
    └── resources.py
```

## Engineering Notes

- Startup failures in `start_deepspace_typert()` must remain non-fatal to the main API (`app/main.py`).
- Update `__init__.py` when changing public exports.
- Validate codegen changes using `backend/scripts/deepspace/generate_typert_artifacts.py`.
