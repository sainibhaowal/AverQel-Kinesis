# 72. Post-Edit Auto-Formatter, MCP Live Events, Git Worktree Isolation, and Voice Dictation

## Use case

DeepSpace agents and users need four workflow capabilities directly inside the workspace loop:
1. Automatically formatting edited source files right after writes (`formatter.py`).
2. Inspecting live asynchronous notifications pushed by connected MCP servers (`mcp_events.py`).
3. Creating isolated `git worktree` checkouts for parallel subagents or risky edits (`worktree.py`).
4. Dictating prompts into the composer with speech-to-text transcription (`voice.py`).

## Why it matters

- **Auto-formatter**: Keeps generated Python, TypeScript/JavaScript, JSON, Markdown, Go, Rust, and shell files clean immediately on write without extra agent turns.
- **MCP Live Events**: Lets both the user (via the **MCP Events** side-panel tab) and the agent (via `list_mcp_events`) observe real-time server notifications such as resource updates or tool-list changes.
- **Git Worktree Isolation**: Prevents parallel subagents or experimental changes from dirtying the user's primary working tree.
- **Voice Dictation**: Enables hands-free prompt entry directly in `DeepSpaceComposer` using the signed-in user's encrypted OpenAI or Google provider credentials, an explicitly declared OpenAI-compatible transcription provider, environment configuration, or a local `whisper` binary.

## How it works

1. **Auto-Formatter** ([formatter.py](file:///home/AverQel/Projects/Projects_Beta/AvrQel KineSis/backend/app/deepspace/services/formatter.py)):
   - Hooked into `_finalize_written_file` in [fs.py](file:///home/AverQel/Projects/Projects_Beta/AvrQel KineSis/backend/app/deepspace/services/tools/fs.py) for `fs_write`, `fs_edit`, `fs_str_replace`, and unified `write`/`edit`.
   - Controlled by `deepspace_auto_format_enabled` in [config.py](file:///home/AverQel/Projects/Projects_Beta/AvrQel KineSis/backend/app/core/config.py).
   - Recomputes the file SHA-256 version and diff metadata if formatting modified the file on disk.
2. **MCP Live Events** ([mcp_events.py](file:///home/AverQel/Projects/Projects_Beta/AvrQel KineSis/backend/app/deepspace/services/mcp_events.py)):
   - `MCPConnectorRuntime._handle_message` in [mcp_runtime.py](file:///home/AverQel/Projects/Projects_Beta/AvrQel KineSis/backend/app/integrations/services/mcp_runtime.py) records incoming server notifications per `(tenant_id, user_id)` scope.
   - Exposed to agents via `list_mcp_events` in [mcp_resource.py](file:///home/AverQel/Projects/Projects_Beta/AvrQel KineSis/backend/app/deepspace/services/tools/mcp_resource.py), over HTTP via `GET /api/v1/mcp/events` and `DELETE /api/v1/mcp/events` in [mcp.py](file:///home/AverQel/Projects/Projects_Beta/AvrQel KineSis/backend/app/integrations/api/mcp.py), and in the UI via [DeepSpaceMCPEventsPanel.tsx](file:///home/AverQel/Projects/Projects_Beta/AvrQel KineSis/frontend/app/dashboard/deepspace/_components/DeepSpaceMCPEventsPanel.tsx).
3. **Git Worktree Isolation** ([worktree.py](file:///home/AverQel/Projects/Projects_Beta/AvrQel KineSis/backend/app/deepspace/services/worktree.py)):
   - Manages isolated checkouts under `<averqel_home>/worktrees/`.
   - Exposed via `worktree_create`, `worktree_list`, and `worktree_remove` in [tools/worktree.py](file:///home/AverQel/Projects/Projects_Beta/AvrQel KineSis/backend/app/deepspace/services/tools/worktree.py), `workspace="worktree"` on `subagent` in [delegation.py](file:///home/AverQel/Projects/Projects_Beta/AvrQel KineSis/backend/app/deepspace/services/tools/delegation.py), `/api/v1/deepspace/worktrees` in [api/worktrees.py](file:///home/AverQel/Projects/Projects_Beta/AvrQel KineSis/backend/app/deepspace/api/worktrees.py), and the **New isolated git worktree** menu action in [DeepSpaceWorkspaceMenu.tsx](file:///home/AverQel/Projects/Projects_Beta/AvrQel KineSis/frontend/app/dashboard/deepspace/_components/DeepSpaceWorkspaceMenu.tsx).
4. **Voice Dictation** ([voice.py](file:///home/AverQel/Projects/Projects_Beta/AvrQel KineSis/backend/app/deepspace/services/voice.py), [voice_sherpa.py](file:///home/AverQel/Projects/Projects_Beta/AvrQel KineSis/backend/app/deepspace/services/voice_sherpa.py)):
   - Primary low-latency local streaming via `sherpa-onnx` (`OnlineRecognizer.from_transducer`, Zipformer int8 model stored in `<averqel_home>/models/stt/`) over WebSocket `WS /api/v1/deepspace/voice/stream` + `POST /api/v1/deepspace/voice/setup`, streaming 16 kHz PCM frames and returning `partial` / `final` transcripts word-by-word.
   - Fallback batch transcription via `GET /api/v1/deepspace/voice/status` and `POST /api/v1/deepspace/voice/transcribe` in [api/voice.py](file:///home/AverQel/Projects/Projects_Beta/AvrQel KineSis/backend/app/deepspace/api/voice.py), wired to the microphone button and real-time audio-synced waveform inside [DeepSpaceComposer.tsx](file:///home/AverQel/Projects/Projects_Beta/AvrQel KineSis/frontend/app/dashboard/deepspace/_components/DeepSpaceComposer.tsx).
   - Provider records are read only for the authenticated tenant and user; API keys are decrypted server-side and never returned to the browser. Google uses the configured chat model (or `speech_to_text.model`) with Gemini audio input. OpenAI uses `whisper-1` unless `speech_to_text.model` overrides it.
   - A custom or other provider is used only when its `metadata_json.speech_to_text` explicitly declares `{"protocol":"openai_compatible","model":"<transcription-model>"}`. The provider must implement the OpenAI `/audio/transcriptions` contract.
   - Standalone environment configuration supports `OPENAI_API_KEY` (optional `OPENAI_BASE_URL`), or `GEMINI_API_KEY` together with `GEMINI_STT_MODEL` (optional `GEMINI_API_BASE_URL`). A configured tenant provider takes precedence over environment credentials of the same provider type. Local `whisper` remains the final fallback.
5. **Application Realtime** ([realtime.ts](file:///home/AverQel/Projects/Projects_Beta/AvrQel KineSis/frontend/lib/realtime.ts), [api.py](file:///home/AverQel/Projects/Projects_Beta/AvrQel KineSis/backend/app/realtime/api.py)):
   - The browser subscribes to authenticated tenant/user event streams through `/api/v1/realtime/ws` and reconnects with its last received cursor.
   - The initial socket opens on the next event-loop turn so React Strict Mode can cancel its development-only effect replay before starting a disposable handshake.
   - The workspace menu checks Git availability before enabling worktree creation. A non-Git folder gets an explanation; the application never runs `git init` automatically.
   - After creation, DeepSpace registers the worktree directory as a workspace using the worktree slug (`name`). The Git branch (`deepspace/<name>`) is not a valid workspace name because `/` is not allowed in workspace names.

## Authorization

Worktree listing and voice-provider status require `conversations:read`.
Creating or removing worktrees and transcribing audio require
`conversations:write`. The built-in `user`, `editor`, and `admin` roles receive
both permissions; the `reader` and `member` aliases inherit the `user` grants.
API keys must include the exact permission in their scopes. The `service` role
does not receive these interactive capabilities by default.

## What to watch for

- Auto-formatting is best-effort and never fails a write when a formatter binary is absent or exits non-zero.
- `remove_worktree` refuses to delete any directory outside `<averqel_home>/worktrees/` so the main repository cannot be removed accidentally.
- Voice transcription returns HTTP `503 VOICE_PROVIDER_UNAVAILABLE` when `sherpa-onnx`, saved/environment speech providers, and local `whisper` are all unavailable. When `sherpa-onnx` is installed, dictation streams offline over `WS /api/v1/deepspace/voice/stream` with live audio-synced waveform bars and word-by-word updates inside the composer input.
- Local single-machine launches (`./start-local.sh`, `run_backend.py`) default `AVERQEL_DESKTOP_LOCAL_RUNTIME=1` so the **Default** workspace resolves to `~/Kinesis` while `~/.averqel-harness` stays dedicated to app data.
- Git repository-root discovery explicitly crosses filesystem mount boundaries for the initial `git rev-parse`; subsequent Git commands run from the resolved repository root. Worktree creation requires an existing Git repository and does not initialize one implicitly.
- A server restart or network interruption can still close an established realtime connection. The browser reconnects with bounded backoff; the brief Strict Mode development mount no longer opens an unnecessary first connection.
- For guided session handoff into a new Git worktree or another directory with a context summary (`POST /deepspace/chats/{conversation_id}/handoff`), see [Chapter 76](76-rich-ui-charts-and-knowledge-graph.md).
