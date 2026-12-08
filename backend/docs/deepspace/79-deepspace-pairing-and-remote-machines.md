# Chapter 79: One-Time Server Pairing & `machine:~/path` Routing

## Use case

Link a remote CLI, desktop, or peer AverQel instance using a short-lived single-use pairing code without configuring SSH port forwarding, and transparently target files or shell commands on paired machines or reviewed SSH hosts with `<machine>:~/path`.

## Why it matters

- **Zero-config pairing**: `POST /api/v1/deepspace/pairing/issue` generates a 300-second single-use pairing code bound to the issuing tenant and user; `POST /api/v1/deepspace/pairing/consume` atomically invalidates the code and issues a scoped machine token.
- **Tenant-isolated machine store**: Paired machine records live under `get_averqel_home()/deepspace_machines/<tenant_id>.json`. Server-issued machine tokens are SHA-256 hashed and verified in constant time (`hmac.compare_digest`); bearer tokens supplied during direct machine registration are encrypted with the configured provider-secret keyring and bound to the tenant, user, and machine ID.
- **Transparent `machine:~/path` routing**: `fs_read`, `fs_write`, `fs_delete`, and `bash` (`cwd`) recognize `<machine>:<path>` (ignoring Windows drive letters and URL schemes) and route to the paired remote tunnel or reviewed `DeepSpaceSshHost`.

## How it works

```mermaid
flowchart LR
  Agent["DeepSpace Tool (fs_read / fs_write / fs_delete / bash)"] -->|"parse_machine_path('gpu-box:~/app.py')"| Router["machine_router.py"]
  Router -->|"Paired Machine (X-DeepSpace-Machine-Id + Bearer token)"| Proxy["Remote /api/v1/deepspace/pairing/proxy/*"]
  Proxy -->|"workspace_root_for containment"| RemoteWS["Remote Tenant Workspace"]
  Router -->|"Reviewed SSH Host fallback"| SSH["ssh_fs / ssh_run"]
```

### API, CLI & Tool Surface

| Surface | Command / Endpoint | Purpose |
| --- | --- | --- |
| API | `POST /api/v1/deepspace/pairing/issue` | Issue a 300s single-use pairing code |
| API | `POST /api/v1/deepspace/pairing/consume` | Consume code once and register machine |
| API | `GET /api/v1/deepspace/pairing/machines` | List paired machines for caller |
| API | `POST /api/v1/deepspace/pairing/machines` | Directly register a paired machine tunnel |
| API | `DELETE /api/v1/deepspace/pairing/machines/{id}` | Remove a paired machine |
| API | `POST /api/v1/deepspace/pairing/proxy/fs/{read,write,delete}` | Workspace-contained remote file operations (machine-token auth) |
| API | `POST /api/v1/deepspace/pairing/proxy/shell` | Workspace-contained remote shell command (machine-token auth) |
| CLI | `deepspace pair issue [--tunnel-url URL]` | Issue pairing code from terminal |
| CLI | `deepspace pair consume --code CODE --name NAME` | Pair client/machine with code |
| CLI | `deepspace machine list \| add \| remove` | Manage paired machines |
| Agent Tool | `machine_list` | Discover paired machines and SSH hosts |

## How to Test

```bash
cd backend
.venv/bin/pytest -q -m unit_no_db tests/unit/test_deepspace_pairing_and_machine_routing.py
.venv/bin/ruff check app/deepspace/services/pairing.py app/deepspace/services/machine_router.py app/deepspace/api/pairing.py app/deepspace/services/tools/machine.py
.venv/bin/mypy --follow-imports=silent app/deepspace/services/pairing.py app/deepspace/services/machine_router.py app/deepspace/api/pairing.py app/deepspace/services/tools/machine.py
```

## What to watch for

- Pairing codes expire after 300 seconds and can only be consumed once.
- Directly registered remote bearer tokens are encrypted at rest; deployments must keep the configured provider-secret keyring available to decrypt them after restart.
- Remote `/proxy/*` endpoints require valid `X-DeepSpace-Machine-Id` and `Authorization: Bearer <token>` headers and enforce `workspace_root_for` containment on the target machine.
- Unknown `<machine>:<path>` prefixes fail closed with `MACHINE_ERROR` rather than falling back to local workspace files.
