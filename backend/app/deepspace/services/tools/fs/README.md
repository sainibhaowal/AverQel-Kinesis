# Filesystem & Code Editing Tools (`services/tools/fs`)

## Overview

`app/deepspace/services/tools/fs/` groups the 11 tool modules responsible for workspace filesystem operations, searching, diffing, patching, code inspection, analysis, LSP, dependency/type graphs, and git worktrees (4,693 LOC total).

## Architectural Decision: Keep Flat at L5

This subpackage already sits at depth L5 (`app/deepspace/services/tools/fs/`). Splitting 11 tool files further into L6 folders would create 1–2 file directories without improving modularity.

## Logical Tree

```text
app/deepspace/services/tools/fs/
├── __init__.py
├── README.md
│
├── [Filesystem I/O & Search]
│   ├── fs.py                  # Core workspace file read/write/list/delete tools (1,195 LOC)
│   ├── fs_search.py           # Pattern, glob, and content search tools (761 LOC)
│   └── fs_win32.py            # Windows-only filesystem helpers via ctypes.WinDLL (597 LOC)
│
├── [Editing, Diffing & Worktrees]
│   ├── diff.py                # Unified diff generation and review tools (362 LOC)
│   ├── patch.py               # Multi-file patch application tools (395 LOC)
│   └── worktree.py            # Git worktree isolation tools (143 LOC)
│
└── [Code Analysis & Intelligence]
    ├── inspect.py             # Structured file/symbol inspection tools (514 LOC)
    ├── analyze.py             # Static code/data analysis tools (187 LOC)
    ├── dependencies.py        # Dependency inspection tools (276 LOC)
    ├── lsp.py                 # Language Server Protocol query tools (139 LOC)
    └── type_graph.py          # Type/symbol graph tools (123 LOC)
```

## Platform Note

- `fs_win32.py` imports `ctypes.WinDLL` at module load and is only imported on Windows hosts.
