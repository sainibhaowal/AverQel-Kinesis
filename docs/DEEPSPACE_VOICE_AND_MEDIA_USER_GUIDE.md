# DeepSpace Voice Dictation, Media Generation, Inline Renderers & Figma Guide

This guide covers DeepSpace's local streaming voice dictation, media generation tools, inline markdown renderers, composer controls, and built-in Figma integration.

---

## 1. Offline Real-Time Voice Dictation (`sherpa-onnx`)

DeepSpace provides **100% local, offline, word-by-word streaming dictation** without sending microphone audio to external browser speech services (`SpeechRecognition` is not used):

- **Engine**: `sherpa-onnx` streaming Zipformer/Transducer (`sherpa-onnx-streaming-zipformer-en-2023-06-26`, `int8` quantized) stored locally in `~/.averqel-harness/models/stt/`.
- **Low-latency WebSocket**: The composer captures 16 kHz mono `Float32Array` PCM frames and streams them over `WS /api/v1/deepspace/voice/stream`, receiving `partial` and `final` transcript events in real time (~50–150 ms per word).
- **Live waveform & input overlay**: While recording, the chat input box displays a pulsing dot, 14 real-time `AudioContext`/`AnalyserNode`-synced waveform bars, a `M:SS` timer, and live partial words directly inside the input area.
- **Model setup & fallback**:
  - `GET /api/v1/deepspace/voice/status` reports availability, `streaming: true`, and `model_ready`.
  - `POST /api/v1/deepspace/voice/setup` downloads the local Zipformer model once if not yet present.
  - `POST /api/v1/deepspace/voice/transcribe` remains available as a batch fallback (OpenAI-compatible `/audio/transcriptions`, Gemini multimodal audio with retry/fallback, or local `whisper` CLI).

---

## 2. Image & Video Generation

DeepSpace includes native workspace media-generation tools alongside `read_image`:

- **Tools**: `generate_image` and `generate_video` save generated `.png` / `.mp4` assets directly inside the active workspace (default `.deepspace/generated/`).
- **HTTP API**:
  - `GET /api/v1/deepspace/media/status`
  - `POST /api/v1/deepspace/media/image`
  - `POST /api/v1/deepspace/media/video`

---

## 3. Specialized Inline UI Renderers

`DeepSpaceMarkdownRenderer` renders specialized fenced code blocks inline:

| Fence language | Renderer |
| --- | --- |
| `latex`, `tex`, `katex`, `math` | KaTeX `BlockMath` typeset equations |
| `mermaid`, `merman` | Interactive Mermaid diagram preview with export controls |
| `diff`, `patch`, `patchmark` | Colored unified `DiffPreview` viewer |

---

## 4. Official Figma Built-In Plugin

The built-in `figma` plugin (`backend/app/deepspace/plugins/builtin/figma/`) is enabled by default and provides `figma_connect_guide`:
- Parses Figma file/node URLs (`file_key`, `node_id`).
- Returns the official Figma MCP endpoint (`https://mcp.figma.com/mcp`) and step-by-step guidance for `design-to-code`, `code-connect`, `create-file`, `diagram`, `library`, and `motion` workflows.

---

## 5. Composer Toolbar & Effort Meter

- Action buttons (`+`, plan, tree, workspace, agent mode, sandbox, attach file, paste, library) sit in the bottom composer row alongside the model selector, compact **Effort Meter** icon (`Gauge` + 3-bar level indicator), microphone button, and send button.

---

## Related Documentation

- `backend/docs/deepspace/72-formatter-mcp-events-worktree-voice.md`
- `backend/docs/deepspace/73-media-patch-pty-figma-renderers.md`
- [DeepSpace Filesystem Guide](DEEPSPACE_FILESYSTEM_USER_GUIDE.md)
- [DeepSpace MCP Guide](DEEPSPACE_MCP_USER_GUIDE.md)
- [DeepSpace Terminal Guide](DEEPSPACE_TERMINAL_USER_GUIDE.md)
