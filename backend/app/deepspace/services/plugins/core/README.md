# DeepSpace Plugins Runtime (`app/deepspace/services/plugins/core`)

Decomposes the former 2,786-line `plugins.py` into `shared.py` (591 LOC — constants, validation, manifest parsing), `discovery.py` (449 LOC — directory/workspace/package/native discovery, scope, policy), `execution.py` (1,028 LOC — handler loading, caging, execution, tool specs, runtime summary), `manifest.py`, `registry_and_scope.py` (owns `_PLUGIN_REGISTRY`), and `state_and_bridge.py` behind `__init__.py` (owns `__all__`). Built-in plugins root resolves via `parents[3] / "plugins" / "builtin"`.
