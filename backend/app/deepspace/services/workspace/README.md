# DeepSpace Workspace, Files & Artifacts (`services/workspace`)

## Overview

`app/deepspace/services/workspace/` organizes DeepSpace's 25 workspace, filesystem, artifact, spill, and code-intelligence modules into **5 cohesive subpackages**. Only `__init__.py` and `README.md` remain at root.

## Directory Tree

```text
app/deepspace/services/workspace/
├── __init__.py
├── README.md
├── core/                     # Workspace roots, registry, snapshots, activity, changes, worktrees (9)
│   ├── __init__.py
│   ├── README.md
│   ├── workspace_activity.py
│   ├── workspace_changes.py
│   ├── workspace_instructions.py
│   ├── workspace_registry.py
│   ├── workspace_registry_db.py
│   ├── workspace_root.py
│   ├── workspace_snapshot.py
│   ├── workspaces.py
│   └── worktree.py
├── files/                    # Filesystem operations and file references (4)
│   ├── __init__.py
│   ├── README.md
│   ├── file_reference_local.py
│   ├── file_reference_prompt.py
│   ├── file_references.py
│   └── filesystem.py
├── artifacts/                # Attachments, library, dataset derivatives, deliverables, media/temp (7)
│   ├── __init__.py
│   ├── README.md
│   ├── attachment_store.py
│   ├── dataset_derivatives.py
│   ├── deliverables.py
│   ├── library_storage.py
│   ├── library_uploads.py
│   ├── media_artifacts.py
│   └── temporary_assets.py
├── spill/                    # Output spill policy and backing store (2)
│   ├── __init__.py
│   ├── README.md
│   ├── spill_policy.py
│   └── spill_store.py
└── code/                     # Formatting, LSP, and type-graph analysis (3)
    ├── __init__.py
    ├── README.md
    ├── formatter.py
    ├── lsp.py
    └── type_graph.py
```
