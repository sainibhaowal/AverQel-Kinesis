# DeepSpace CLI & TUI (`app/deepspace/cli`)

## Overview

`app/deepspace/cli/` provides terminal, headless, and interactive TUI entry points for interacting with the DeepSpace runtime.

## Module Layout

| File | Responsibility |
| --- | --- |
| `__init__.py`, `__main__.py` | Package marker and `python -m app.deepspace.cli` entry point. |
| `main.py` | CLI argument parsing and command dispatch. |
| `client.py` | API client communicating with the local DeepSpace backend. |
| `headless.py` | Non-interactive headless execution profile. |
| `mini.py` | Lightweight terminal interaction mode. |
| `tui.py` | Interactive terminal UI frontend. |
| `terminal_render.py` | Terminal formatting and output rendering helpers. |
