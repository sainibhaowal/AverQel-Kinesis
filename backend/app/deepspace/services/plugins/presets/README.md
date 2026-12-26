# `presets` Package

Façade package for DeepSpace agent preset definitions, resolution, state persistence, and enablement (split from `presets.py`). All public symbols remain importable from `app.deepspace.services.plugins.presets`.

## Structure

| Module | LOC | Responsibility |
| --- | --- | --- |
| `__init__.py` | 79 | Façade re-exporting all preset types, helpers, services, and `__all__`. |
| `shared.py` | 1,090 | `AgentPreset`, `PresetResolution`, exceptions, custom preset builders, tool-name helpers, and preset resolution utilities. |
| `state.py` | 396 | `PresetStateService` for persisting and querying preset state and user custom settings. |
| `enablement.py` | 255 | `PresetEnablementService` and `effective_preset_resolution()`. |
