# Workspace Core (`services/workspace/core`)

## Modules

- `workspace_root.py` — Canonical workspace root resolution and path-boundary guards.
- `workspaces.py` — Workspace lifecycle and management service.
- `workspace_registry.py`, `workspace_registry_db.py` — Registered workspace discovery and DB persistence.
- `workspace_activity.py` — Activity event recording and retrieval.
- `workspace_changes.py` — Changed-file tracking and diffs.
- `workspace_instructions.py` — Workspace instruction loading (`AGENTS.md`, etc.).
- `workspace_snapshot.py` — Workspace snapshotting helpers.
- `worktree.py` — Git worktree isolation management.
