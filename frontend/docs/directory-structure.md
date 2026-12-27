# Directory Structure & Placement Standards

## Top-Level Layout

```text
frontend/
├── app/                     # Next.js App Router pages, layouts, styles, components
│   ├── components/          # Shared cross-feature UI components
│   │   ├── dashboard/       # Authenticated shell (sidebar, header, layout chrome)
│   │   ├── providers/       # LLM/OAuth provider forms, codex bridge, dialogs, display
│   │   └── ui/              # Design primitives (brand, feedback, overlays, navigation, data-display)
│   ├── context/             # React context providers (e.g., ThemeContext)
│   ├── dashboard/           # Feature routes (deepspace, query, documents, mcp, settings)
│   ├── documentation/       # Legacy documentation redirect handlers
│   ├── styles/              # Modular CSS partials imported by app/globals.css
│   │   └── themes/          # Light-theme harmonization and surface hierarchy rules
│   └── globals.css          # Ordered @import manifest for Tailwind + styles/
├── docs/                    # Frontend engineering documentation (this folder)
├── e2e/                     # Playwright end-to-end specifications
├── lib/                     # Framework-agnostic utilities, API clients, crypto, storage
│   ├── api/                 # Low-level HTTP/auth client helpers
│   ├── auth/                # Session device identity, crypto, role helpers
│   ├── domain/              # Brand, MCP/provider APIs, realtime, release metadata
│   ├── export/              # Client-side export (PDF, DOCX, XLSX, CSV, table export)
│   ├── storage/             # Local DB, client-owned storage, note helpers
│   └── streaming/           # Shared streaming transport/parser helpers
├── public/                  # Static files served at URL root (images, icons, logos)
├── scripts/                 # Dev/build environment bootstrap shell scripts
├── tests/                   # Vitest unit/component tests organized by domain
└── types/                   # Shared ambient and domain TypeScript definitions
```

## Feature-Local Organization Pattern

Each major dashboard feature keeps private code beside its route using Next.js
private folders (`_components/`, `_lib/`), which are excluded from routing:

- `app/dashboard/deepspace/_components/`:
  - `cards/` — Approval, plan review, question, start, handoff, revert, and modal cards
  - `composer/` — Message composer, slash menu, file mentions, mode/workspace menus
  - `library/` — Library drawer, preview, file workspace, formatters, media artifacts
  - `markdown/` — Split helpers and visual previews for `DeepSpaceMarkdownRenderer`
  - `panels/` — Side panel, jobs, schedules, MCP events, sources, subagents, team, memory
  - `side-panel/` — Split tab implementations for `DeepSpaceSidePanel`
  - `thinking-panel/` — Split formatters, activity blocks, timeline entries, subagent rail
  - `thread-view/` — Split constants, virtualization math, and `MessageBubble`
  - `visuals/` — Rich content, chart/diff/math renderers, payload cards, export controls
  - `workspace/` — Editor, terminal, workflow editor, trajectory, goal bar, scroll tracker
- `app/dashboard/deepspace/_lib/`:
  - `api/` — Feature API clients (`agent-mode`, `browser`, `conversation`, `goal`, etc.)
  - `modules/` — Module registry, built-in slots, constants, markdown, selection helpers
  - `streaming/` — Stream event types, token metrics, model/reasoning selection, task plan
  - `thread/` — Split `deepspace-thread` reducer, hydration, mission runtime, diff stats
  - `workspace/` — Workspace tree/panel APIs, upload helpers, native file drag
- `app/dashboard/query/_components/`:
  - `banners/`, `blocks/`, `chart-block/`, `citations/`, `code-block/`, `composer/`, `messages/`, `panels/`
- `app/dashboard/query/_lib/`:
  - `query-thread/` — Split helpers for `query-thread-reducer.ts`
- `app/dashboard/mcp/_components/`:
  - `cards/`, `controls/`, `modals/`

## Naming Conventions

| Artifact                 | Convention                               | Example                                       |
| ------------------------ | ---------------------------------------- | --------------------------------------------- |
| React components         | `PascalCase.tsx`                         | `DeepSpaceSidePanel.tsx`, `RoundedSelect.tsx` |
| Hooks / utilities / APIs | `kebab-case.ts`                          | `query-thread-reducer.ts`, `workspace-api.ts` |
| CSS partials             | `kebab-case.css`                         | `composer-and-streaming.css`                  |
| Unit / component tests   | `*.test.ts` / `*.test.tsx`               | `deepspace-thread-tool-id.test.ts`            |
| E2E specs                | `*.spec.ts`                              | `documents-hub-workflows.spec.ts`             |
| Barrels / entry shims    | Match original module name or `index.ts` | `deepspace-thread.ts`                         |

Avoid naming a file identically to a sibling folder when it creates import
ambiguity.

## Folder Size & README Policy

- Prefer grouping folders into domain subfolders when direct entries exceed 7.
- **Tool- and URL-constrained flat directories** intentionally remain flat:
  - `frontend/` root — Required tool configuration files (`package.json`, `tsconfig.json`, `next.config.ts`, `vitest.config.mts`, `playwright.config.ts`, etc.).
  - `public/mcp/`, `public/providers/` — Served verbatim at `/mcp/*` and `/providers/*`; moving files changes public asset URLs.
  - `e2e/` — Referenced by filename in `package.json` scripts (`e2e:smoke`, `e2e:documents`).
  - `app/` and `app/dashboard/` — Next.js App Router segments directly define URLs.
- Every directory contains a concise `README.md` summarizing its purpose,
  contents, and conventions.
