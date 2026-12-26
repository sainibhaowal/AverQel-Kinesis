# DeepSpace Remote, SSH & Terminals (`services/remote`)

## Overview

`app/deepspace/services/remote/` implements SSH sessions, SSH config/RPC/runtime helpers, local/remote terminal backends, PTY daemons, PowerShell preamble, terminal preferences/sanitization, shell activity tracking, machine routing, and remote pairing across 13 modules (7,732 LOC total).

## Logical Tree

```text
app/deepspace/services/remote/
├── __init__.py
├── README.md
│
├── [SSH & Remote Machines]
│   ├── ssh.py                    # SSH session management (677 LOC)
│   ├── ssh_config.py             # SSH config parsing and host resolution (133 LOC)
│   ├── ssh_rpc.py                # Remote filesystem RPC helper pool (app/main.py) (485 LOC)
│   ├── ssh_runtime/              # Remote helper bootstrap, runtime, terminals & streams package
│   ├── machine_router.py         # Transparent `<machine>:~/path` routing (250 LOC)
│   └── pairing.py                # Single-use server pairing codes & registry (446 LOC)
│
└── [Terminals, PTY & Shell]
    ├── terminals.py              # Terminal session manager (2,907 LOC)
    ├── terminal_backend.py       # Backend abstraction (114 LOC)
    ├── terminal_preferences.py   # Terminal preferences store (117 LOC)
    ├── terminal_sanitizer.py     # Output/escape sanitization (157 LOC)
    ├── pty_daemon.py             # Persistent PTY daemon management (223 LOC)
    ├── pwsh_preamble.py          # PowerShell initialization preamble (59 LOC)
    └── shell_activity.py         # Shell activity tracking (184 LOC)
```

## Packaging & Path Notes

- `ssh_remote_helper.py` remains at `app/deepspace/services/ssh_remote_helper.py` because `backend/averqel-backend.spec` embeds it explicitly by path. `ssh_runtime/runtime.py` resolves it via `Path(__file__).resolve().parent.parent.parent / "ssh_remote_helper.py"`.
- `terminals.py` resolves `package_root` via `Path(__file__).resolve().parents[4]`.
