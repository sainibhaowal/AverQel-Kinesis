# Frontend Engineering Documentation

Engineering reference for the AverQel Kinesis `frontend/` workspace (Next.js 16,
React 19, TypeScript 5, Tailwind CSS v4, Vitest, and Playwright).

> Scope: architecture, module boundaries, conventions, state/streaming, styling,
> security, and verification for engineers working inside `frontend/`. For
> end-user product help, see `KineSIS_Web/web/app/docs/`.

## Documents

| Document                                                       | Purpose                                                                     |
| -------------------------------------------------------------- | --------------------------------------------------------------------------- |
| [architecture.md](./architecture.md)                           | Runtime modes, App Router structure, build targets, and refactoring backlog |
| [directory-structure.md](./directory-structure.md)             | Top-level tree, placement rules, naming conventions, and README policy      |
| [module-boundaries.md](./module-boundaries.md)                 | Import direction rules, `@/` alias conventions, and barrel guidelines       |
| [state-and-streaming.md](./state-and-streaming.md)             | Thread reducers, durable replay, stream protocols, and optimistic state     |
| [styling-and-design-system.md](./styling-and-design-system.md) | Tailwind v4 setup, modular `app/styles/` cascade, and theme layers          |
| [testing-and-quality.md](./testing-and-quality.md)             | Vitest, isolated Playwright E2E, TypeScript, ESLint, and build verification |
| [security-and-desktop.md](./security-and-desktop.md)           | CSP, static Electron export headers, secret boundaries, and sanitization    |

## Quick Commands

Run from `frontend/` (Node.js 22, pnpm 10.28.2):

```bash
pnpm dev           # Local Next.js dev server (webpack)
pnpm lint          # ESLint (Next core-web-vitals + TypeScript)
npx tsc --noEmit   # Strict TypeScript type-checking
pnpm test          # Vitest unit/component test suite (jsdom, serialized files)
pnpm e2e           # Isolated Playwright browser E2E suite
pnpm build         # Production Next.js build
```

For desktop static export packaging, set `BUILD_TARGET=desktop` (driven by the
Electron packaging scripts under `applications/desktop/`).

## Related Repository Documentation

- [`../README.md`](../README.md) — Workspace overview and feature summaries
- [`../AGENTS.md`](../AGENTS.md) — Coding-agent and Next.js version rules
- [`../e2e/README.md`](../e2e/README.md) — Playwright suite isolation and artifacts
- [`../tests/README.md`](../tests/README.md) — Vitest directory layout
- [`../../AGENT_ENGINEERING_STANDARD.md`](../../AGENT_ENGINEERING_STANDARD.md) — Repository engineering standard
