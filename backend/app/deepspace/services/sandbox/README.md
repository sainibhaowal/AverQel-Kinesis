# DeepSpace Sandbox & OS Containment (`services/sandbox`)

## Overview

`app/deepspace/services/sandbox/` implements cross-platform process containment and execution sandboxing across 13 modules (4,519 LOC total).

## Logical Tree

```text
app/deepspace/services/sandbox/
├── __init__.py
├── README.md
│
├── [Cross-Platform Core] (2,727 LOC)
│   ├── native_containment.py      # Native containment manager (initialized in app/main.py) (459 LOC)
│   ├── sandbox_backend.py         # Sandbox backend abstraction and bwrap builder (750 LOC)
│   ├── sandbox_executor.py        # Sandboxed execution driver (413 LOC)
│   ├── sandbox_mode.py            # Sandbox mode definitions (192 LOC)
│   ├── sandbox_mode_fence.py      # Mode boundary enforcement fence (56 LOC)
│   ├── process_inspector.py       # Process tree inspection helpers (467 LOC)
│   └── subprocess_stdio.py        # Shared subprocess stdio spawning helpers (390 LOC)
│
├── [Linux Isolation] (536 LOC)
│   ├── landlock.py                # Landlock sandbox wrapper (254 LOC)
│   └── landlock_launcher.py       # Co-located Landlock launcher helper (282 LOC)
│
└── [Windows Isolation] (1,255 LOC)
    ├── windows_acl.py             # Windows ACL sandbox wrapper (311 LOC)
    ├── windows_acl_launcher.py    # Co-located Windows ACL launcher helper (562 LOC)
    ├── windows_job.py             # Windows Job Object containment (210 LOC)
    └── windows_pty_host.py        # Windows PTY host wrapper (172 LOC)
```

## Co-location Invariant

- `landlock.py` locates `landlock_launcher.py` via `Path(__file__).with_name(...)`.
- `windows_acl.py` locates `windows_acl_launcher.py` via `Path(__file__).with_name(...)`.
- Keep each launcher beside its parent module if ever splitting into `linux/` and `windows/` subfolders.
