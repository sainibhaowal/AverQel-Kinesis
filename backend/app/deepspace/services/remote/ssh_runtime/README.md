# `ssh_runtime` Package

Façade package for DeepSpace SSH runtime execution, remote terminal sessions, and byte-stream registries (split from `ssh_runtime.py`). All public symbols remain importable from `app.deepspace.services.remote.ssh_runtime`.

## Structure

| Module | LOC | Responsibility |
| --- | --- | --- |
| `__init__.py` | 58 | Public façade re-exporting all runtime, terminal, stream, and helper symbols plus `__all__`. |
| `shared.py` | 596 | Exceptions, key/workspace path resolution, remote shell command builders, metadata parsers, and dataclasses (`RemoteFile`, `RemoteEntry`, `RemotePathInfo`). |
| `runtime.py` | 403 | `SshRuntime` class for remote command execution and file operations (resolves `ssh_remote_helper.py` via `parents[2]`). |
| `terminals.py` | 611 | `SshTerminalSession`, `SshTerminalRead`, `SshTerminalManager`, `_drain_stream`, and `ssh_terminal_manager()`. |
| `streams.py` | 386 | `SshStreamSession`, `SshStreamRead`, `SshStreamRegistry`, and `ssh_stream_registry()`. |
