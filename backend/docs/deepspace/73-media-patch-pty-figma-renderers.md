# 73. Media Generation, Multi-File `apply_patch`, Persistent Daemonized PTYs, Specialized UI Renderers, and Official Figma Plugin

## Use case

DeepSpace supports four additional end-to-end developer & creative workflows:
1. Generating images and videos directly into the workspace (`generate_image`, `generate_video`).
2. Applying multi-file Codex/OpenCode patches atomically in a single tool call (`apply_patch`).
3. Persisting terminal PTY metadata and scrollback logs across backend/UI restarts (`pty_daemon.py`).
4. Rendering LaTeX, Mermaid (`mermaid`/`merman`), and unified diffs (`diff`/`patch`/`patchmark`) inline alongside the built-in official Figma plugin (`plugins/builtin/figma/`).

## Why it matters

- **Media generation**: Complements `read_image` with provider-aware image and video generation through native tools and authenticated HTTP endpoints.
- **Multi-file `apply_patch`**: Cuts round-trips when refactoring across multiple files, while still enforcing workspace boundary checks, auto-formatting, and file-observation tracking.
- **Persistent daemonized PTYs**: Prevents losing terminal context and scrollback when the server or UI reloads.
- **Specialized UI renderers & Figma**: Ensures `latex`/`katex`, `merman`/`mermaid`, and `patchmark`/`diff`/`patch` blocks render richly in chat, and surfaces official Figma MCP (`https://mcp.figma.com/mcp`) guidance out of the box.

## How it works

1. **Image & Video Generation** (`app/deepspace/services/media_gen.py`, `tools/media_gen.py`, `api/media.py`):
   - Exposes `generate_image` and `generate_video` native tools plus `GET /api/v1/deepspace/media/status`, `POST /api/v1/deepspace/media/image`, and `POST /api/v1/deepspace/media/video`.
   - Uses the signed-in user's enabled provider configurations and encrypted API keys. Built-in protocols support OpenAI Images/Sora and Google Gemini Interactions. Other providers can opt into the OpenAI-compatible protocol using `metadata_json.media_generation` with `protocol: "openai_compatible"` and explicit image/video models. Each model value may be one string or a list of supported model names. The compatible protocol requires `/images/generations`, `/images/edits`, and `/videos` create/status/content endpoints; provider names alone do not imply media support. The Google defaults are `gemini-nano-banana-2.1` for images and `gemini-omni-1.2-flash` for videos; provider/model access remains account-dependent.
   - The `media_models` tool and status endpoint list all configured models without making billable requests. A requested model is matched against the selected provider's advertised models; duplicate model names require `provider_config_id`. Output paths stay inside the requested account-owned workspace and files are written atomically. Tool-level provider failures are returned as tool errors rather than aborting the chat stream.
   - Standalone local installs may use `OPENAI_API_KEY` and/or `GEMINI_API_KEY` when there is no saved provider configuration for that provider. Keys are never included in status output.
   - Gemini image requests pass supported aspect ratio and 1K/2K/4K output size through the Interactions API. Gemini video requests use stored Interactions and URI delivery, wait until the generated file is `ACTIVE`, then download it through the Files API. DeepSpace attempts to delete the Interaction after download; if deletion fails, provider retention settings apply. Image interactions use `store: false`.
   - Reference inputs must be image paths inside the active workspace. Gemini video requests mark image-anchored generation explicitly; the OpenAI-compatible video adapter accepts one opening frame. Explicit ending frames are supported by the Gemini adapter and rejected by the OpenAI-compatible adapter. Silent video output (`sound: false`) is rejected because the current adapters cannot guarantee it.
   - Video duration is validated per adapter before any provider request: Gemini accepts 3–15 seconds; the OpenAI-compatible path accepts 4, 8, 12, 16, or 20 seconds. Gemini accepts up to six reference images.
2. **Multi-File `apply_patch`** ([tools/patch.py](file:///home/AverQel/Projects/Projects_Beta/AvrQel KineSis/backend/app/deepspace/services/tools/patch.py)):
   - Accepts Codex patch operations (`*** Add File`, `*** Update File`, `*** Delete File`, optional `*** Move to`) and ordinary unified diffs. The parser is in [codex_patch.py](file:///home/AverQel/Projects/Projects_Beta/AvrQel KineSis/backend/app/deepspace/utils/codex_patch.py).
   - Preflights all workspace-relative paths and hunks before writing. Updates and deletes require existing files; additions and move destinations must not already exist. Parse/path errors include a recovery hint so the model can check the active workspace and retry with corrected operations.
   - Each completed file write is atomic. If a caught error occurs during a multi-file patch, the tool restores the pre-patch snapshots; if restoration itself fails, it reports the paths that need review. This is not a guarantee against process termination or power loss during a multi-file operation.
   - Applies edits, runs `format_file_if_enabled`, and returns per-file diffs.
3. **Persistent Daemonized PTYs** ([pty_daemon.py](file:///home/AverQel/Projects/Projects_Beta/AvrQel KineSis/backend/app/deepspace/services/pty_daemon.py), [terminals.py](file:///home/AverQel/Projects/Projects_Beta/AvrQel KineSis/backend/app/deepspace/services/terminals.py), [workspace.py](file:///home/AverQel/Projects/Projects_Beta/AvrQel KineSis/backend/app/deepspace/api/workspace.py)):
   - Stores session records and 512 KiB scrollback logs under `<averqel_home>/pty_daemon/`, exposing `GET /api/v1/deepspace/chats/{conversation_id}/terminals/persisted` and `POST /api/v1/deepspace/chats/{conversation_id}/terminals/{session_id}/restore`.
4. **UI Renderers & Official Figma Plugin**:
   - [DeepSpaceMarkdownRenderer.tsx](file:///home/AverQel/Projects/Projects_Beta/AvrQel KineSis/frontend/app/dashboard/deepspace/_components/DeepSpaceMarkdownRenderer.tsx) renders `latex`/`tex`/`katex`/`math` via `BlockMath`, `mermaid`/`merman` via `MermaidPreview`, and `diff`/`patch`/`patchmark` via `DiffPreview`.
   - [plugins/builtin/figma/](file:///home/AverQel/Projects/Projects_Beta/AvrQel KineSis/backend/app/deepspace/plugins/builtin/figma/deepspace-plugin.json) registers `figma_connect_guide` and official Figma MCP metadata.

## Authorization

Media-provider status requires `conversations:read`. Image and video
generation require `conversations:write`. Built-in interactive roles receive
these grants as documented in [chapter 72](72-formatter-mcp-events-worktree-voice.md);
API keys must carry the exact scope.

## What to watch for

- Generation requires a configured credential and a model that supports the requested media operation. “Configured” status does not verify account access, billing, model availability, or provider uptime.
- Provider APIs and model availability change. Set `media_generation.models.image` and `media_generation.models.video` to explicit model strings or lists in provider metadata. Add a provider only when its API matches a built-in protocol or the documented OpenAI-compatible protocol. This integration does not claim support for arbitrary provider APIs or every model at every provider.
- Configured model choices are not live-tested until a user performs a generation. Provider-specific options that are not implemented are rejected instead of silently ignored.
- Gemini's Interactions API can retain video job input/output while the job runs. DeepSpace requests cleanup after completion, but the provider's retention policy applies if cleanup fails.
- `apply_patch` only updates/deletes existing workspace-relative paths. For new files, use `*** Add File: <path>`; it will refuse to overwrite an existing add/move destination. On a returned error, read its `recovery_hint` and inspect the active workspace before retrying. Caught failures trigger rollback, but abrupt process termination cannot be made transactionally atomic across several files.
