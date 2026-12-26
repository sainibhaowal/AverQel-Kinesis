# DeepSpace Plugins, Extensions & Presets (`services/plugins`)

## Overview

`app/deepspace/services/plugins/` manages plugin discovery, hot-module reload (HMR), declarative extensions, agent presets, settings forms, and slash commands across 6 modules (7,103 LOC total).

## Logical Tree

```text
app/deepspace/services/plugins/
├── __init__.py
├── README.md
│
├── [Plugin & Extension Runtime]
│   ├── plugins.py              # Plugin loader, lifecycle, and built-in discovery (2,786 LOC)
│   ├── plugin_hmr.py           # Development hot-module reload watcher (app/main.py) (501 LOC)
│   └── extensions.py           # Declarative extension loading and validation (549 LOC)
│
└── [Presets, Settings & Commands]
    ├── presets/                # Agent mode/preset definitions, state & enablement package
    ├── settings_forms.py       # Plugin/preset settings form schema helpers (995 LOC)
    └── slash_commands.py       # Slash-command registry and parser (578 LOC)
```

## Path Invariant

- `plugins.py` locates bundled built-in plugins via `Path(__file__).resolve().parents[2] / "plugins" / "builtin"`.
- `core/` (renamed from `plugins/plugins/` to avoid duplicate nesting) and `presets/` are decomposed into cohesive façade packages.
