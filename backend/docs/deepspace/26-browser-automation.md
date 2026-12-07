# 26. Browser Automation

DeepSpace can drive a Playwright browser process through its Python API. This
is the automation surface for JavaScript-heavy pages and interactive browser
work; it is separate from the embedded browser panel.

## Use case

- The user wants the agent to interact with websites that require JavaScript execution, complex authentication flows, or dynamic content
- The agent needs to perform actions the embedded browser panel cannot: file uploads, complex drag-and-drop, canvas/WebGL interaction, multiple tabs
- A deployment wants full browser automation without embedding a browser in the UI

## Why it matters

- The embedded browser panel is limited to CDP over a single tab in the same process
- Playwright launches a real browser process, with a browser context owned by each conversation
- The agent gets 16 dedicated tools: navigate, click, type, fill, select, hover, wait, screenshot, evaluate, get_content, pdf, new_tab, switch_tab, close_tab, download, drag_drop
- Runs in a separate external process; browser isolation and network policy remain deployment responsibilities

## How it works

### Architecture

1. **Configuration**: `deepspace_browser_automation_enabled` plus optional browser, viewport, timeout, proxy, and download settings.
2. **Runtime**: `BrowserAutomationRuntime` starts Playwright's browser server through `spawn_with_stdio`, then connects the Python API to its private loopback WebSocket endpoint. Browser descendants inherit the shared POSIX process group or Windows Job.
3. **Tools**: 16 native tools use the conversation's page to navigate, inspect, and interact.
4. **Lifecycle**: A browser session starts on first tool use and is stopped on conversation cleanup or explicit close.
5. **Sidebar Login Sync**: Both the Python `BrowserManager` (web/API sidebar runtime) and the Electron desktop `<webview>` export cookies and active-origin `localStorage` into an AES-GCM encrypted per-`(tenant_id, user_id, conversation_id)` bridge (`browser_storage_bridge.py`). When the agent runs `browser_*` tools—even in a separate Celery worker—the headless Playwright runtime loads and merges that login state (`sync_storage_state`) while leaving the visible sidebar tab untouched.
6. **Availability**: The runtime status endpoint reports the Playwright package and browser availability. DeepSpace omits these tool schemas while the feature is disabled or its runtime prerequisites are missing.

The desktop runtime uses the Playwright package from its local backend and a
browser installed on the device. It checks the configured Playwright browser
cache before system Chromium, Chrome, Edge, or Brave. It does not automate the visible Electron
Browser tab or use the user's regular browser profile unless an external CDP
endpoint is explicitly configured.

### Settings

| Setting | Type | Default | Description |
|---------|------|---------|-------------|
| `deepspace_browser_automation_enabled` | bool | `true` | Master switch |
| `deepspace_browser_automation_playwright_executable` | str | `"playwright"` | Retained for configuration compatibility; the current runtime uses the installed Python package. |
| `deepspace_browser_automation_browser_type` | enum | `"chromium"` | Browser: chromium/firefox/webkit |
| `deepspace_browser_automation_headless` | bool | `true` | Headless mode |
| `deepspace_browser_automation_viewport_width` | int | `1280` | Viewport width |
| `deepspace_browser_automation_viewport_height` | int | `720` | Viewport height |
| `deepspace_browser_automation_default_timeout_ms` | int | `30000` | Default timeout |
| `deepspace_browser_automation_max_timeout_ms` | int | `300000` | Max allowed timeout |
| `deepspace_browser_automation_screenshot_on_error` | bool | `true` | Auto-screenshot on failure |
| `deepspace_browser_automation_record_video` | bool | `false` | Record video of session |
| `deepspace_browser_automation_downloads_dir` | str | `null` | Download directory |
| `deepspace_browser_automation_proxy` | dict | `null` | Proxy configuration |
| `deepspace_browser_automation_cdp_endpoint` | str | `null` | Optional external Chrome/Chromium CDP endpoint (`http://` or `ws://`) to attach to instead of launching a new browser |

### Tool reference

| Tool | Mode | Description |
|------|------|-------------|
| `browser_navigate` | read | Navigate to an HTTP(S) web URL with a wait condition. It does not open local `file://` URLs. |
| `browser_click` | write | Click element by selector |
| `browser_type` | write | Type text into element |
| `browser_fill` | write | Fill input field |
| `browser_select` | write | Select dropdown options |
| `browser_hover` | read | Hover over element |
| `browser_wait` | read | Wait for navigation or element |
| `browser_screenshot` | read | Capture screenshot (full page, element, clip region, or custom `viewport_width`/`viewport_height`) and attach it to chat artifacts and model vision input |
| `browser_evaluate` | write | Execute JavaScript in page |
| `browser_get_content` | read | Get page HTML/text/JSON |
| `browser_pdf` | read | Generate PDF of page |
| `browser_new_tab` | read | Open new tab |
| `browser_switch_tab` | read | Switch to tab by index |
| `browser_close_tab` | read | Close current tab |
| `browser_download` | write | Trigger file download |
| `browser_drag_drop` | write | Drag and drop between elements |

### Example usage

```python
# Agent uses the tools naturally
await browser_navigate(url="https://github.com", wait_until="networkidle")
await browser_click(selector="a[href='/login']")
await browser_fill(selector="input[name='login']", value="myuser")
await browser_fill(selector="input[name='password']", value="mypass")
await browser_click(selector="input[type='submit']")
screenshot = await browser_screenshot(full_page=True)
```

## What to watch for

- **Dependencies**: Kinesis desktop builds include the Playwright Python package but do not bundle a browser binary. The runtime checks the Playwright browser cache, then installed Chromium, Chrome, Edge, or Brave executables; runtime status reports when none is found. Automation launches a separate managed browser profile and does not control the visible Electron Browser tab by default.
- **Process containment**: The Playwright server and its browser descendants are launched through the shared process owner. The endpoint binds to loopback and uses a random path token; the Python client connects over Playwright's browser protocol.
- **Browser scratch space**: Browser profiles use the configured `TMPDIR` first and fall back to `/tmp` or a private `~/.cache/averqel/browser` directory. Keep the selected path writable and short because Chromium rejects long temporary socket paths.
- **Resource usage**: Each session launches a full browser; monitor memory/CPU
- **Sandbox**: OS process containment ends the server and its browser descendants together. It does not create the shell's filesystem cage; configure filesystem and network restrictions at host level.
- **Approvals**: Ordinary browser clicks, typing, and downloads do not pause in Full access. Actions with recognizable high-impact target/input text and page JavaScript execution require confirmation. Write-capable Full access extension/plugin handlers retain their confirmation gate. This check uses the tool arguments and does not inspect arbitrary page semantics.
- **Not a replacement**: The embedded browser panel remains for simple fetch/read tasks; automation is for complex interactions
- **Local files**: Browser navigation accepts HTTP(S) only. Never convert a local path to `file://`; use an authorized file/document reader. `browser_pdf` exports the current web page and does not extract text from a local PDF. If a PDF has no extracted Library text, ask the user to import or upload it before summarizing.
- **Video recording**: Generates large files; enable only for debugging
- **Proxy support**: Configure via `deepspace_browser_automation_proxy` setting
- **Video/Downloads**: Require writable directories; configure via settings
