# Testing & Quality Gates

## Test Layers

| Layer            | Command                                                      | Config                 | Scope                                      |
| ---------------- | ------------------------------------------------------------ | ---------------------- | ------------------------------------------ |
| TypeScript       | `npx tsc --noEmit`                                           | `tsconfig.json`        | Strict type-checking across app and tests  |
| Lint             | `pnpm lint`                                                  | `eslint.config.mjs`    | Next.js core-web-vitals + TypeScript rules |
| Unit / Component | `pnpm test`                                                  | `vitest.config.mts`    | `tests/**/*.test.{ts,tsx}` in jsdom        |
| Focused Vitest   | `pnpm vitest run <path>`                                     | `vitest.config.mts`    | Fast feedback for a single module/domain   |
| E2E (all)        | `pnpm e2e`                                                   | `playwright.config.ts` | Isolated loopback Next server + test sink  |
| E2E (suites)     | `pnpm e2e:smoke`, `pnpm e2e:deepspace`, `pnpm e2e:documents` | `package.json`         | Targeted browser workflow suites           |
| Production Build | `pnpm build`                                                 | `next.config.ts`       | Verifies bundling, compiler, and routes    |

## Why Vitest Runs With `fileParallelism: false`

Mermaid and several browser DOM APIs keep process-global state in jsdom.
Serializing test files prevents cross-file theme/renderer contamination while
exercising the real production rendering paths.

## Test Isolation Guarantees

- Local Playwright E2E starts its own loopback-only Next server, ignores
  `.local` runtime settings, and proxies `/api/v1/:path*` to the closed local
  test sink `127.0.0.1:9`.
- External E2E targets require both `DEEPSPACE_E2E_BASE_URL` and
  `DEEPSPACE_E2E_ALLOW_EXTERNAL=1`. See
  `../../backend/docs/security/isolated-test-runs.md`.
- Never point tests at active development, staging, or production services.

## Pre-Completion Verification Checklist

1. Run `npx tsc --noEmit` — verify zero new errors.
2. Run `pnpm lint` on changed paths (or full `pnpm lint`).
3. Run focused Vitest tests covering every modified module and full `pnpm test`
   after cross-cutting refactors.
4. Report exact pass/fail/skip counts and any pre-existing failures separately.
