# Frontend Architecture

## Technology Stack

| Layer         | Technology                                                                  | Notes                                                              |
| ------------- | --------------------------------------------------------------------------- | ------------------------------------------------------------------ |
| Framework     | Next.js `16.4.5`                                                            | App Router, React Compiler enabled (`reactCompiler: true`)         |
| UI Runtime    | React `19.2.3`                                                              | Function components, hooks, concurrent transitions                 |
| Language      | TypeScript `^5`                                                             | `strict: true`, `isolatedModules: true`, `noEmit: true`            |
| Styling       | Tailwind CSS `^4`                                                           | `@tailwindcss/postcss`, modular CSS partials via `app/globals.css` |
| Testing       | Vitest `4.1.12` + Playwright `1.60.0`                                       | jsdom unit/component tests; isolated loopback E2E                  |
| Editors / Viz | CodeMirror 6, Tiptap 3, BlockNote, xterm.js, Mermaid, Vega/Vega-Lite, KaTeX | Browser-only rendering; optional Node `canvas` aliased to `false`  |

## Runtime Modes

```mermaid
flowchart LR
  Source["frontend/ (Next.js App Router)"] --> Dev["pnpm dev (webpack, :10030)"]
  Source --> Web["pnpm build (standard / STANDALONE=1)"]
  Source --> Desktop["BUILD_TARGET=desktop (output: 'export')"]
  Source --> E2E["PLAYWRIGHT_E2E=1 (isolated loopback proxy -> 127.0.0.1:9)"]
  Desktop --> Electron["Electron loopback server supplies CSP & headers"]
```

- **Web development (`pnpm dev`)**: Runs `next dev --webpack` after
  `scripts/ensure-runtime-dirs.sh` and `scripts/run-with-runtime-env.sh`.
- **Desktop static export (`BUILD_TARGET=desktop`)**: Uses `output: "export"`
  with `images: { unoptimized: true }`. Static exports cannot emit Next.js
  HTTP `headers()` or `rewrites()`, so the Electron loopback server enforces
  the equivalent CSP and security headers at runtime.
- **Isolated E2E (`PLAYWRIGHT_E2E=1`)**: Proxies `/api/v1/:path*` to the closed
  local sink `http://127.0.0.1:9/api/v1/:path*` so browser tests can never hit
  an active developer API.

## Build Configuration Notes (`next.config.ts`)

- **Turbopack & Webpack parity**: Both alias `@aws-sdk/client-s3` to
  `lib/empty-module.ts` / `false` because browser bundles must never pull in
  server object-storage SDK code. Webpack also disables Node `canvas` for Vega.
- **Version-sensitive Next.js APIs**: Check `node_modules/next/dist/docs/`
  before adopting new Next.js APIs or configuration options (see
  `frontend/AGENTS.md`).

## App Router Layout

- `app/layout.tsx` — Root shell, global providers, and `app/globals.css` import
- `app/(auth)` / `app/login`, `app/signup`, `app/welcome` — Entry and auth flows
- `app/dashboard/` — Authenticated product workspace:
  - `deepspace/` — Agentic chat, workspace side panel, library, workflows, terminal, browser
  - `query/` — Grounded Query chat, citations, rich visualizations, provenance
  - `documents/` — Document hub, detail viewer, and organization tools
  - `mcp/` — Remote MCP marketplace, provider details, and policy controls
  - `settings/` — Profile, workspace, provider, and DeepSpace runtime settings
- `app/documentation/` — Legacy redirect routes aligned with the public docs site

## Monolithic Component Decomposition Status

All 8 previously oversized files (> 1,300 LOC) have been decomposed into
focused submodules, custom hooks, and split test suites:

| Former File                                                              | Split Result                                                                                                                                                                                                                                            |
| ------------------------------------------------------------------------ | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| `app/dashboard/deepspace/_components/DeepSpaceChatClient.tsx`            | Orchestrator + `chat-client/` (`chat-client-shared.ts`, `useChatClientSetup.ts`, `useChatVisualAndGallery.ts`, `useChatClientActions.ts`, `useChatQueueActions.ts`, `useChatClientLifecycle.ts`, `useChatThreadActions.ts`, `useChatContextMetrics.ts`) |
| `app/dashboard/deepspace/_components/composer/DeepSpaceComposer.tsx`     | Orchestrator + `composer-panel/` (`composer-shared.tsx`, `useComposerController.ts`, `useComposerVoiceDictation.ts`, `ComposerToolbarLeft.tsx`, `ComposerModelAndSend.tsx`, `ComposerSendControls.tsx`, `ComposerPortals.tsx`)                          |
| `app/dashboard/documents/page.tsx`                                       | View + `_components/` (`documents-hub-shared.tsx`, `useDocumentsHub.ts`)                                                                                                                                                                                |
| `app/dashboard/deepspace/_components/library/DeepSpaceLibraryDrawer.tsx` | View + `library-drawer/` (`library-drawer-shared.tsx`, `useLibraryDrawer.ts`)                                                                                                                                                                           |
| `app/dashboard/query/_components/QueryPageClient.tsx`                    | View + `query-page/` (`query-page-shared.tsx`, `useQueryPage.ts`)                                                                                                                                                                                       |
| `tests/deepspace/conversation/deepspace-chat-history-sync.test.tsx`      | Split into `deepspace-chat-history-sync.test.tsx` + `deepspace-chat-queue-and-replay.test.tsx`                                                                                                                                                          |
| `app/dashboard/documents/[id]/DocumentDetailClient.tsx`                  | View + `_components/` (`document-detail-shared.ts`, `useDocumentDetail.tsx`)                                                                                                                                                                            |
| `app/dashboard/deepspace/_lib/thread/thread-reducer.ts`                  | Split into `thread-reducer.ts`, `thread-stream-event.ts`, and `thread-durable-sync.ts`                                                                                                                                                                  |
