# `computer_use` Package

Façade package for DeepSpace desktop/GUI computer-use runtimes and native tool handlers (split from `computer_use.py`). All public symbols and `COMPUTER_USE_TOOLS` remain importable from `app.deepspace.services.tools.web_os.computer_use`.

## Structure

| Module | LOC | Responsibility |
| --- | --- | --- |
| `__init__.py` | 54 | Façade re-exporting runtime classes, tool handlers, `COMPUTER_USE_TOOLS`, and `__all__`. |
| `shared.py` | 440 | `ComputerUseUnavailableError`, `ComputerUseConfig`, subprocess/image helpers, `computer_use_unavailable_reason()`, `get_computer_runtime()`, and `shutdown_computer_runtime()`. |
| `local_runtime.py` | 304 | `LocalComputerRuntime` driving the host X display. |
| `vnc_runtime.py` | 508 | `_keysym`, `RFBClient`, `_vnc_auth_response`, and `VNCComputerRuntime` (`Xvfb` + `x11vnc`). |
| `tools.py` | 361 | Pydantic tool argument schemas, `_computer_*` handlers, and `COMPUTER_USE_TOOLS`. |
