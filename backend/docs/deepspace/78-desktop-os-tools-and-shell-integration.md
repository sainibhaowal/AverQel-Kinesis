# 78. Desktop OS Tools, Deep Links, Auto-Updater & OS Notifications

AverQel Kinesis's Electron desktop shell integrates directly with DeepSpace for
native OS awareness and background workflows:

1. **Agent Desktop OS Tools (`desktop_*`)**: Cross-platform screen capture for
   vision, clipboard read/write, safe local app & URL launching, and open
   window listing.
2. **Deep Links (`averqel://`)**: OS protocol registration (`averqel://deepspace?chatId=...`)
   with cold-start, `second-instance`, and macOS `open-url` routing.
3. **Native OS Toast Notifications**: Background desktop notifications when a
   DeepSpace run finishes or requires approval, with click-to-focus routing.
4. **Electron Auto-Updater**: Background release checks via `electron-updater`
   with user confirmation before downloading and automatic install on quit.
5. **Categorized Native Tools Catalogue UI**: Settings inventory displaying the
   total native tool count and every built-in DeepSpace tool grouped by category.

For release qualification, the Linux and Windows installer jobs launch the
packaged shell on disposable runners. They check that a window opens, the
bundled local API becomes ready, and the API stops after the window closes.
See [release operations](../../../.github/RELEASE_SECURITY.md) for target
coverage and remaining distribution checks.

---

## Use case

- Ask DeepSpace *"Look at my screen and explain this error"* (`desktop_screenshot`)
  or *"Format the JSON on my clipboard"* (`desktop_read_clipboard` / `desktop_write_clipboard`).
- Ask DeepSpace *"Which windows do I have open?"* (`desktop_list_windows`) or
  *"Open VS Code / open this localhost URL"* (`desktop_open_app` / `desktop_open_url`).
- Click an `averqel://deepspace?chatId=<id>` link from a browser, terminal, or
  OAuth callback to jump straight to that session.
- Minimize Kinesis during a long DeepSpace task and get a native OS toast when
  the run completes or pauses for approval.

## Why it matters

- **Zero shell injection**: `desktop_open_app` uses `execFile` / `spawn` with
  literal arguments and rejects shell metacharacters; `desktop_open_url` allows
  only `http://` and `https://` URLs.
- **Vision-ready screenshots**: `desktop_screenshot` captures the monitor under
  the user's cursor, resizes the model PNG to `<=1568px` on the long edge, and
  returns a `512px` JPEG thumbnail for chat artifact persistence.
- **Trusted IPC boundary**: Every Electron IPC handler checks `isAverQelSender`,
  and backend tool RPCs flow exclusively over the user's authenticated
  `/deepspace/codex-runtime/ws` channel.

---

## How it works

### 1. Desktop OS Tools RPC Architecture

| Layer | File | Responsibility |
|---|---|---|
| Native Tool Specs | `backend/app/deepspace/services/tools/desktop_os.py` | Declares `DESKTOP_OS_TOOLS`, Pydantic schemas, read/write modes, and `image_base64` normalization. |
| Registry & Policy | `backend/app/deepspace/services/tools/__init__.py`, `permission_presets.py`, `presets.py` | Registers `DESKTOP_OS_TOOLS`, gates via `deepspace_desktop_tools_enabled`, and marks read-only tools safe in `AutoReviewEngine.SAFE_TOOLS`. |
| Vision & Artifacts | `backend/app/deepspace/services/chat_service/turns/tool_calls.py`, `tools.py` | Queues `desktop_screenshot` into `state.pending_images` and persists artifacts under `provider_type="desktop_os"`. |
| Backend RPC Bridge | `backend/app/deepspace/services/desktop_tool_bridge.py`, `api/codex_runtime.py` | Sends `desktop_tool_request` and awaits `desktop_tool_result` (up to `8 MB` frame size). |
| Renderer Relay | `frontend/app/components/providers/CodexRuntimeBridge.tsx` | Relays `desktop_tool_request` to `window.electron.desktopTools.dispatch`. |
| Electron Main | `applications/desktop/electron/desktop-tools.cjs`, `main.cjs`, `preload.cjs` | Executes allowlisted OS actions with `request_id` deduplication and macOS Screen Recording / Automation checks. |

### 2. Deep Links (`averqel://`)

- `applications/desktop/electron/deep-links.cjs` registers `averqel` via
  `app.setAsDefaultProtocolClient("averqel")` (and `build.protocols` in
  `applications/desktop/package.json`).
- Valid hosts map to in-app routes: `deepspace` -> `/dashboard/deepspace`,
  `query` -> `/dashboard/query`, `documents` -> `/dashboard/documents`,
  `mcp`/`connectors` -> `/dashboard/mcp`, `settings` -> `/dashboard/settings`,
  `providers` -> `/dashboard/settings/providers`, `auth` -> `/login`.
- Cold-start links in `process.argv` are buffered until `CodexRuntimeBridge`
  calls `window.electron.deepLinks.ready()`.

### 3. Native OS Notifications & Auto-Updater

- `applications/desktop/electron/notifications.cjs` manages `Notification`
  instances keyed by `tag` (`MAX_POSTED_NOTIFICATIONS = 40`). Clicking a
  notification calls `showWindow` + `focusWindow` and emits
  `notifications:activated`.
- `frontend/app/dashboard/deepspace/_components/DeepSpaceChatClient.tsx` shows a
  notification when a run completes (`onFinally`) or requires approval
  (`pendingApprovalPrompt`) while the window is hidden or unfocused.
- `applications/desktop/electron/auto-updater.cjs` configures `electron-updater`
  with `autoDownload = false` and `autoInstallOnAppQuit = true`, prompting for
  download and restart confirmation via native dialogs.

### 4. Categorized Native Tools Catalogue UI

- `backend/app/deepspace/services/plugins.py` (`categorize_native_tool`,
  `plugin_runtime_summary`) emits `counts.all_native_tools`,
  `native_tool_categories`, and `native_tools_catalogue`.
- `frontend/app/dashboard/settings/deepspace/_components/PluginInventoryTab.tsx`
  renders the **Native tools catalogue** with category filter pills and search.

---

## What to watch for

- **macOS permissions**: `desktop_screenshot` requires macOS Screen Recording
  permission (`permission_denied:screen`) and `desktop_list_windows` requires
  macOS Automation permission (`permission_denied:automation`).
- **Offline desktop**: When AverQel Desktop is not connected, `desktop_os`
  tools return `status: "unavailable"` with `error_code: "DESKTOP_RUNTIME_OFFLINE"`
  instead of crashing the turn.
- **Release packaging**: Configure `build.publish` in
  `applications/desktop/package.json` and run `pnpm --dir applications/desktop install`
  before shipping live auto-update feeds.

---

## Verification commands

```bash
# Electron desktop modules (auto-updater, deep links, notifications, desktop OS tools)
node --test \
  applications/desktop/tests/auto-updater.test.cjs \
  applications/desktop/tests/deep-links.test.cjs \
  applications/desktop/tests/notifications.test.cjs \
  applications/desktop/tests/desktop-tools.test.cjs

# Backend Desktop OS tools & runtime parity
backend/.venv/bin/pytest -q -m unit_no_db \
  backend/tests/unit/test_deepspace_desktop_os_tools.py \
  backend/tests/unit/test_deepspace_runtime_manifest_parity.py

# Frontend TypeScript & Vitest integration
pnpm --dir frontend exec tsc --noEmit
pnpm --dir frontend exec vitest run \
  tests/deepspace/desktop-shell-integration.test.tsx \
  tests/deepspace/plugins/deepspace-plugin-inventory.test.tsx \
  tests/deepspace/plugins/deepspace-plugin-api.test.ts
```
