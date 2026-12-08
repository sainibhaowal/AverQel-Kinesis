# Chapter 77: DeepSpace Interactive Terminal TUI

## Use case

Run DeepSpace directly inside any terminal (VS Code integrated terminal, bash, zsh, or SSH) from any project folder, while sharing the exact same conversations, workspaces, checkpoints, and history with the Kinesis Desktop/Web UI.

## Why it matters

- **One shared core, two interfaces**: The Terminal TUI is a thin terminal face over the same `/api/v1/deepspace/chats/*` HTTP + SSE backend that powers the Electron/Next.js app. Every prompt you run in the terminal is immediately persisted in the shared database and appears in the Desktop/Web App's History panel (and vice versa).
- **Zero-config workspace detection**: Launching `deepspace` inside `/path/to/my-repo` automatically detects the folder and Git branch/worktree, registers/binds it as the active workspace, and selects (or creates) a conversation for that workspace.
- **Clean separation of app data**: Prompt history (`tui_history.txt`), execution checkpoints, and turn snapshots are stored inside `get_averqel_home()` (`~/.averqel-harness`), never polluting your project directory.

## How it works

```mermaid
flowchart LR
  Term["Terminal TUI (cwd)\npython -m app.deepspace.cli"] -->|"HTTP + SSE\n/api/v1/deepspace/chats/*"| API["Kinesis Local/Remote API"]
  Web["Kinesis Desktop / Web App"] -->|"HTTP + SSE\n/api/v1/deepspace/chats/*"| API
  API --> DB["Shared Conversations, Messages & Workspaces DB"]
  API --> Home["~/.averqel-harness\n(checkpoints, turn snapshots, tui_history.txt)"]
  Term -.->|"Detects cwd + git branch"| WS["Project Directory / Worktree"]
```

### Launching from Any Directory

From any project folder (with the Kinesis backend running):

```bash
# Launch in the current directory (full-screen TUI):
PYTHONPATH="/path/to/AvrQel KineSis/backend" python3 -m app.deepspace.cli

# Launch in inline scrollback mini mode (no alternate-screen takeover):
PYTHONPATH="/path/to/AvrQel KineSis/backend" python3 -m app.deepspace.cli mini /path/to/project
# or:
PYTHONPATH="/path/to/AvrQel KineSis/backend" python3 -m app.deepspace.cli tui --mini /path/to/project
```

Both full-screen TUI and inline `mini` mode automatically render ````mermaid```` diagram blocks into Unicode box-and-arrow diagrams and LaTeX math (`$...$`, `$$...$$`, `\(...\)`, `\[...\]`) into Unicode mathematical notation via `app/deepspace/cli/terminal_render.py`.

Optional environment variables:
- `AKS_API_URL`: Backend URL (defaults to `http://127.0.0.1:8000`)
- `AKS_API_TOKEN`: Bearer token when authentication is enabled

### Slash Commands & Keyboard Shortcuts

| Command / Shortcut | Action |
| --- | --- |
| `/help` | Show all slash commands and shortcuts |
| `/new [title]` / `Ctrl+N` | Start a new DeepSpace session bound to the current workspace |
| `/sessions` / `Ctrl+L` | List recent DeepSpace sessions (shared with Desktop/Web History) |
| `/open <n\|id>` | Switch to a session by number or conversation ID |
| `/workspace [path]` | Show or switch the active workspace directory |
| `/handoff <branch\|path>` | Hand off session to a new Git worktree branch or another directory |
| `/revert [message_id]` | Apply a time-machine revert to a message snapshot |
| `/resume` / `Ctrl+R` | Resume an interrupted turn from its crash-recovery checkpoint |
| `/approve` / `/deny` | Approve or deny a pending tool execution request |
| `/stop` / `Esc` | Cancel the currently streaming turn |
| `/btw <question>` | Ask an ephemeral side question without polluting main history |
| `/clear` | Clear the local terminal transcript view |
| `/quit` / `Ctrl+C` | Exit the DeepSpace TUI |

## How to Test

### 1. Automated Unit Tests (Safe, No Active DB Required)

```bash
cd backend
pytest -n 0 -m unit_no_db tests/unit/test_deepspace_tui.py tests/unit/test_deepspace_cli.py tests/unit/test_deepspace_cli_main.py tests/unit/test_deepspace_terminal_render_and_mini.py
ruff check app/deepspace/cli/client.py app/deepspace/cli/main.py app/deepspace/cli/tui.py app/deepspace/cli/mini.py app/deepspace/cli/terminal_render.py tests/unit/test_deepspace_tui.py tests/unit/test_deepspace_terminal_render_and_mini.py
mypy --follow-imports=silent app/deepspace/cli/client.py app/deepspace/cli/main.py app/deepspace/cli/tui.py app/deepspace/cli/mini.py app/deepspace/cli/terminal_render.py
```

### 2. End-to-End Live Verification (Terminal + Desktop/Web History Sync)

1. Start the Kinesis backend (or open the Kinesis Desktop app).
2. Open a terminal inside any project directory and launch the TUI:
   ```bash
   PYTHONPATH="/path/to/AvrQel KineSis/backend" python3 -m app.deepspace.cli
   ```
3. Confirm the header bar shows your current folder and `(git:<branch>)` if it is a Git repository.
4. Send a prompt (e.g., `"List the files in this workspace"`). Verify live `tool_start`, `tool_result`, and `delta` streaming.
5. Open the Kinesis Desktop/Web UI → **DeepSpace** → **History** panel: confirm the exact same conversation and messages appear immediately.
6. Test `/handoff fix/tui-test`, `/revert`, `/sessions`, `/new`, and `/resume`.

## What to watch for

- **Shared history**: Deleting or rewinding a session from either the TUI or the Desktop/Web UI affects the same database record.
- **Unreachable backend**: If the backend is not running, the TUI opens in `OFFLINE` status and reports the target URL (`AKS_API_URL`) without crashing.
