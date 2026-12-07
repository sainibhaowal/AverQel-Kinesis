# Chapter 76: Rich UI Cards, Extended Charts, Knowledge Graphs, and Global Quick-Switcher

## Use case

DeepSpace and the broader Kinesis desktop shell provide rich interactive UI surfaces for search results, MCP tool approvals, multi-dimensional charts, memory/document graph exploration, and keyboard-first navigation across the workspace.

## Why it matters

- **Readable tool & search outputs**: `web_search` results render in tabbed `All / Web / Images / News` views with link previews and an image lightbox instead of raw JSON dumps.
- **Safer, clearer MCP approvals**: Mail and calendar MCP tool calls render interactive `EmailComposeCard` and `CalendarEventCard` previews so operators can review recipients, subject, schedule, and body before approving (`approved`) or cancelling (`denied`).
- **Domain-separated charts & knowledge graphs**: DeepSpace (`DeepSpaceChartBlock`, `MemoryPanel`) and Query/Documents Hub (`ChartBlock`, `/dashboard/documents`) keep their schemas, APIs, and data strictly separated while sharing low-level SVG/Canvas primitives.
- **Fast desktop navigation**: `Cmd+K` / `Ctrl+K` opens `GlobalCommandMenu` from anywhere in the dashboard to jump directly to DeepSpace chats, Query conversations, Documents Hub files, Sources, Providers, MCP Servers, or Settings.

## How it works

### 1. Architecture Overview

```mermaid
flowchart TB
  subgraph Shell["Dashboard Shell (layout.tsx)"]
    CmdK["GlobalCommandMenu (Cmd+K / Ctrl+K)"]
  end

  subgraph DeepSpace["DeepSpace Surface"]
    DSChart["DeepSpaceChartBlock\n(radar-chart, gauge-chart, stat-row)"]
    DSMem["MemoryPanel (List | Graph)\nDeepSpace Memories, Tags, Chats"]
    DSApproval["DeepSpaceApprovalCard\n(EmailComposeCard, CalendarEventCard)"]
    DSTool["ToolRichPayload\n(SearchResultsTabs, SharedRichWidgetCard)"]
    DSMd["DeepSpaceMarkdownRenderer\n(card / widget fences)"]
  end

  subgraph QueryDocs["Query & Documents Hub Surface"]
    QChart["Query ChartBlock\n(radar-chart, gauge-chart, stat-row)"]
    QWeb["QueryComposer Web On/Off\n(web_search_enabled -> SearchResultsTabs)"]
    DocsGraph["Documents Hub (List | Graph)\nFiles, Formats, Tags"]
    QMd["Query MarkdownRenderer\n(card / widget fences)"]
  end

  subgraph SharedUI["Shared Stateless UI Primitives"]
    ExtraCharts["ExtraChartVisuals.tsx"]
    KG["KnowledgeGraphViewer.tsx\n(3D/2D Canvas, Legends, Inspector)"]
    Widgets["RichWidgetCards.tsx\n(9 card/widget types)"]
    SearchTabs["SearchResultsTabs.tsx"]
  end

  DSChart --> ExtraCharts
  QChart --> ExtraCharts
  DSMem --> KG
  DocsGraph --> KG
  DSTool --> SearchTabs
  DSTool --> Widgets
  DSMd --> Widgets
  QMd --> Widgets
  QWeb --> SearchTabs
  CmdK --> DeepSpace
  CmdK --> QueryDocs
```

### 2. Extended Chart Types (`radar-chart`, `gauge-chart`, `stat-row`)

Both DeepSpace and Query support three additional `chart_type` values alongside `line`, `bar`, `area`, `scatter`, and `pie`:

| `chart_type` | Minimum Points | Best For |
| --- | --- | --- |
| `radar-chart` | 2+ (ideal 3–8) | Multi-axis capability, latency, or score comparisons |
| `gauge-chart` | 1+ | Single KPI target or percentage SLA gauge |
| `stat-row` | 1+ | Compact KPI metric cards (with optional `unit` / `delta`) |

**Separation guarantee**:
- DeepSpace uses `backend/app/deepspace/api/library.py` (`DatasetChartSchema`), `frontend/app/dashboard/deepspace/_lib/deepspace-stream.ts`, and `DeepSpaceChartBlock.tsx`.
- Query uses `backend/app/query/schemas/structured_response.py`, `backend/app/query/schemas/stream_events.py`, `backend/app/query/services/answer_service.py`, `chart-parser.ts`, `stream-protocol.ts`, and `ChartBlock.tsx`.

### 3. Shared Rich Cards & MCP Approval Cards

`frontend/app/components/ui/RichWidgetCards.tsx` dispatches `card` / `widget` fenced JSON blocks (and matching tool outputs) across both DeepSpace and Query:
- `email-compose` → `EmailComposeCard.tsx` (also used interactively in `DeepSpaceApprovalCard.tsx`)
- `calendar-event` → `CalendarEventCard.tsx` (also used interactively in `DeepSpaceApprovalCard.tsx`)
- `weather-card`, `twitter-card`, `pricing-card`, `github-stars-button`, `author-tooltip`, `holo-card`, `raised-button`

Example fenced `card` block:

````markdown
```card
{
  "card_type": "weather-card",
  "location": "San Francisco",
  "temperature": 18,
  "condition": "Partly Cloudy",
  "humidity": "65%"
}
```
````

### 4. Interactive 3D/2D Knowledge Graph Viewer

```mermaid
flowchart LR
  Input["Domain Nodes & Edges\n(MemoryPanel OR Documents Hub)"] --> Physics["3D/2D Force-Directed Physics\n(Fibonacci sphere init + spring edges)"]
  Physics --> Canvas["HiDPI Canvas Renderer\n(3D perspective, depth sort, glow)"]
  Canvas --> Mouse["Mouse Controls\nDrag node to stretch | Drag bg to Orbit/Pan | Wheel Zoom"]
  Canvas --> Panel["Control Panel & Legends\nZoom, Rotate/Pan Pad, 2D/3D, Auto-Rotate, Play/Pause, PNG Export"]
  Canvas --> Hover["Hover Pop-up Card"]
  Canvas --> Inspector["Node Inspector Drawer\nDetails, Neighbors, Domain Actions"]
```

- **DeepSpace (`MemoryPanel.tsx`)**: Toggle `List | Graph` in the Memory header to explore `Personal`, `Session`, `Global`, and `Pending` memories, `#tag` hubs, and `Conversation` links. Inspector actions call `Edit Memory` (`openEdit`) and `Forget` (`forgetMemory`).
- **Documents Hub (`frontend/app/dashboard/documents/page.tsx`)**: Toggle `List | Graph` in the filter bar to explore documents (colored by status: `Document`, `Quarantined`, `Failed`, `Processing`), file formats, and `#tags`. Inspector actions call `Inspect Document` (`DocumentInspector`) and `Ask in Query` (`/dashboard/query?docId=...`).

### 5. Global Command Menu (`Cmd+K` / `Ctrl+K`)

`frontend/app/components/layout/GlobalCommandMenu.tsx` is mounted in `DashboardLayout` (`frontend/app/dashboard/layout.tsx`) and indexes:
- Navigation & Settings routes
- DeepSpace chats (`/deepspace/chats` → `/dashboard/deepspace?conversation=<id>`)
- Query conversations (`/chats` → `/dashboard/query`)
- Documents (`listDocuments()` → `/dashboard/query?docId=<id>`)
- Sources/Connectors (`listConnectors()`), Providers (`listProviders()`), and MCP Servers (`listMCPServers()`)

### 6. Turn-by-Turn Snapshots & Time-Machine Revert

DeepSpace captures a content-addressed workspace snapshot on every turn (`turns/prepare.py` on `user` message creation and `events.py` on `assistant` turn completion) via `backend/app/deepspace/services/turn_snapshots.py`:

```mermaid
sequenceDiagram
  participant User
  participant Modal as DeepSpaceRevertModal
  participant API as /deepspace/chats/{id}/revert
  participant Store as TurnSnapshotService

  User->>Modal: Click Revert on any message
  Modal->>API: GET /revert/preview?message_id=...
  API->>Store: Diff target snapshot vs current workspace
  Store-->>Modal: Changed files + unified diffs
  User->>Modal: Select files & optional rewind_messages
  Modal->>API: POST /revert
  API->>Store: Save pre_revert backup, restore selected files
  API-->>Modal: Restored/removed counts + has_undo_revert
```

- **Routes (`backend/app/deepspace/api/chats.py`)**:
  - `GET /deepspace/chats/{conversation_id}/snapshots`
  - `GET /deepspace/chats/{conversation_id}/revert/preview?message_id=...`
  - `POST /deepspace/chats/{conversation_id}/revert` (`message_id`, `selected_paths`, `rewind_messages`)
  - `POST /deepspace/chats/{conversation_id}/revert/undo`
- **Selective flexibility**: Users choose per-file checkboxes with unified diff previews, whether to keep or rewind later messages, and can undo the last revert in one click.

### 7. Durable Write-Ahead Execution Claims & Crash-Recovery Resume

DeepSpace persists write-ahead execution claims and step checkpoints (`backend/app/deepspace/services/execution_claims.py`) under `averqel_home/deepspace_execution_claims/{tenant_id}/{conversation_id}.json`:

```mermaid
stateDiagram-v2
  [*] --> running: claim_turn (prepare.py + boot_id)
  running --> running: checkpoint_step (round.py)
  running --> completed: release_claim (settle.py)
  running --> stopped_by_user: user manual stop
  running --> interrupted: app crash / restart (boot_id mismatch) or LLM error
  interrupted --> running: Resume button (same conversation_id)
  interrupted --> dismissed: user dismisses checkpoint
```

- `turns/prepare.py` calls `claim_turn(...)` before tool/LLM execution begins.
- `turns/round.py` calls `checkpoint_step(...)` on each round (`round_index`, `last_tool`, `partial_answer`).
- `turns/settle.py` calls `release_claim(...)` with `"completed"`, `"stopped_by_user"`, or `"interrupted"`.
- On restart or conversation reopen, `GET /deepspace/chats/{conversation_id}/recovery` reconciles stale `"running"` claims from dead processes (`process_boot_id` mismatch) to `"interrupted"`.
- In `DeepSpaceComposer.tsx`, an interrupted checkpoint transforms the **Send** button into **Resume** so the user continues on the **exact same `conversation_id`** (`resume_from_checkpoint: true`).

### 8. Cross-Workspace Session Handoff / Move

From the DeepSpace workspace menu (**Hand off / Move session…**), users can move or fork an active conversation into either:
1. A **new isolated Git worktree / branch** inside the current repo (`mode: "worktree"`, optional `branch_name` and `base_ref`), or
2. **Another existing workspace** (`mode: "workspace"`) or **new directory path** (`mode: "directory"`).

```mermaid
flowchart LR
  Modal["DeepSpaceHandoffModal\n(worktree | workspace | directory)"] --> API["POST /deepspace/chats/{id}/handoff"]
  API -->|"mode: worktree"| WT["create_worktree + register workspace"]
  API -->|"mode: workspace"| WS["find_workspace"]
  API -->|"mode: directory"| DIR["create_workspace(target_path)"]
  WT --> Bind["Optional Fork + WorkspaceSelectionService.set_workspace"]
  WS --> Bind
  DIR --> Bind
  Bind --> Note["Append Handoff Context Summary Message"]
```

`POST /deepspace/chats/{conversation_id}/handoff` (`backend/app/deepspace/api/chats.py`) creates/registers the target workspace or worktree, optionally forks into a new linked session (`create_new_session`), binds `WorkspaceSelectionService` to the destination, and records a handoff context summary message so the agent continues cleanly in the new working directory.

### 9. Interactive Terminal TUI (`deepspace` / `deepspace tui`)

`backend/app/deepspace/cli/tui.py` provides a full-screen interactive Terminal TUI (`prompt_toolkit`) that can be launched from any directory in VS Code's terminal or any shell (`python -m app.deepspace.cli` or `python -m app.deepspace.cli tui [path]`):
- **Automatic workspace & Git detection**: `detect_workspace_context(cwd)` resolves the current working directory (and Git root/branch if in a repo) and binds it to the active DeepSpace conversation, while keeping all app cache, checkpoints, and snapshots under `get_averqel_home()` (`~/.averqel-harness`).
- **Live SSE & Slash Commands**: Streams live `delta`, `tool_start`, `tool_result`, and `approval_required` events, and exposes `/new`, `/sessions`, `/open`, `/workspace`, `/handoff`, `/revert`, `/resume`, `/approve`, `/deny`, `/clear`, and `/quit` (plus `Ctrl+N`, `Ctrl+R`, `Ctrl+L`, `Ctrl+C`).

### 10. Inline Diff Line Review Comments & Quote-to-Composer

```mermaid
flowchart LR
  Diff["DeepSpaceSidePanel Diff\n(FileReviewTab / PreviewPanelTab)"] -->|"Click or Shift+Click lines"| Table["InlineDiffCommentTable.tsx\n(inline comment box)"]
  Table -->|"Attach to Composer"| State["DeepSpaceChatClient\n(reviewComments[])"]
  State --> Chips["DeepSpaceComposer\n(review comment chips)"]
  Chips -->|"Send"| Prompt["formatReviewCommentsPrompt()\n(review-comments.ts)"]
```

In `frontend/app/dashboard/deepspace/_components/DeepSpaceSidePanel.tsx` (`FileReviewTab` and `PreviewPanelTab`), `InlineDiffCommentTable.tsx` lets users click any diff line number (or `Shift+Click` for a range `Lstart-Lend`) to open an inline PR-style review comment box. Attached comments (`LineReviewComment`) appear as removable chips above `DeepSpaceComposer.tsx` and are bundled by `formatReviewCommentsPrompt` (`frontend/app/dashboard/deepspace/_lib/review-comments.ts`) into one structured prompt when submitted via `DeepSpaceChatClient.tsx`.

## What to watch for

- **No cross-surface data leakage**: `KnowledgeGraphViewer` and `ExtraChartVisuals` are pure stateless UI components; DeepSpace never reads Documents Hub state into `MemoryPanel`, and Query never mutates DeepSpace state.
- **Standard `card` fallback**: Fenced `card` blocks without a recognized `card_type` / `widget_type` continue rendering as `RichInfoCard` in DeepSpace and `CardBlock` in Query.
- **Safe links**: External `href` / `url` fields in `SearchResultsTabs` and `RichWidgetCards` only accept `http://` or `https://` URLs.
- **Snapshot path confinement**: `TurnSnapshotService` resolves every path against `workspace_root` and rejects paths outside the conversation's authorized workspace.
