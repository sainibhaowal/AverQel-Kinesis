# Chapter 80: Ephemeral `/btw` Side-Question Mode (DeepSpace & Query)

## Use case

Ask quick side questions during a DeepSpace or Query session using the current conversation's context (and optional highlighted snippet) without saving extra messages to the main thread or creating a persistent fork.

## Why it matters

- **Zero thread pollution:** Ephemeral `/btw` calls never write messages, runs, or session-log events to the main conversation database.
- **Context-aware:** Automatically includes recent messages from the active DeepSpace or Query conversation plus any highlighted snippet and ephemeral follow-up history inside the side panel.
- **Three fast triggers:**
  1. Slash command: `/btw <question>` in the composer (Web/Desktop, Terminal TUI, and Mini CLI).
  2. Dedicated toolbar button & shortcut: **BTW** button (`Ctrl+Shift+B` / `Cmd+Shift+B`).
  3. Selection tooltip: highlight text in any DeepSpace or Query reply and click **Ask BTW**.

## How it works

| Surface | Endpoint / Trigger | Behavior |
| --- | --- | --- |
| DeepSpace API | `POST /api/v1/deepspace/chats/{conversation_id}/btw` | Tenant/user-verified read-only context Q&A |
| Query API | `POST /api/v1/chats/{conversation_id}/btw` | Tenant/user-verified read-only context Q&A |
| Shared Service | `app/system/services/btw_service.py` (`run_ephemeral_btw`) | Resolves active chat provider via `ProviderSelectionService` |
| Web / Desktop UI | `frontend/app/components/ui/BtwSidePanel.tsx` | Floating side-question drawer linked to active chat |
| TUI / Mini CLI | `/btw <question>` in `tui.py` / `mini.py` | Prints `[BTW]` and `[BTW ANSWER]` locally |

## How to Test

```bash
cd backend
.venv/bin/pytest -q -m unit_no_db tests/unit/test_btw_side_question.py
cd ../frontend
pnpm exec vitest run tests/components/BtwSidePanel.test.tsx
```
