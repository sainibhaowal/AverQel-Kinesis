# DeepSpace Host Services (`services/host`)

## Overview

`app/deepspace/services/host/` encapsulates local desktop host integration: embedded SPA/web serving, route registration, index rendering, cross-platform directory picking, host identity, open-in-app launching, plugin inventory, and host telemetry (2,420 LOC total). `__init__.py` (118 LOC) exposes the package surface.

## Directory Tree

```text
app/deepspace/services/host/
├── __init__.py                    # Package export façade (118 LOC)
├── README.md
├── index_renderer.py              # Host index HTML rendering helper (111 LOC)
├── route_registry.py              # Host route registration helpers (141 LOC)
├── spa_dist_server.py             # Static SPA bundle server for local mode (217 LOC)
├── web_server.py                  # Embedded host HTTP server utilities (267 LOC)
├── directory_picker/              # Multi-strategy directory picker (684 LOC)
│   ├── __init__.py                # Strategy façade (48 LOC)
│   ├── auto.py                    # Automatic strategy selection (115 LOC)
│   ├── browse.py                  # In-app directory browser backend (190 LOC)
│   ├── native.py                  # Native OS picker dialog wrapper (181 LOC)
│   └── seam.py                    # Picker abstraction seam/protocol (150 LOC)
├── identity/
│   ├── __init__.py
│   └── service.py                 # Host identity resolution (115 LOC)
├── open_in_app/
│   ├── __init__.py
│   └── service.py                 # OS open-in-application launcher (443 LOC)
├── plugin_inventory/
│   ├── __init__.py
│   └── service.py                 # Installed plugin inventory service (107 LOC)
└── telemetry/
    ├── __init__.py
    └── service.py                 # Host telemetry reporting service (217 LOC)
```

## Structural Assessment

- **`directory_picker/`** is properly factored into 4 cohesive modules behind `__init__.py` (`seam.py`, `auto.py`, `browse.py`, `native.py`).
- **`identity/`, `open_in_app/`, `plugin_inventory/`, and `telemetry/`** are currently single-file subpackages (`service.py` only, each imported from 1 file). They are clean and intentional extension slots, though flattening them into `<name>_service.py` directly under `host/` is a safe option if they are not expected to grow.
- **Zero dead modules:** Every module and subpackage is actively imported within `backend/app/`.
