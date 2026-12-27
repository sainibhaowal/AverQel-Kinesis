# Module Boundaries & Import Rules

## Dependency Direction

Keep imports flowing downward through the layers below to prevent circular
coupling between features and shared infrastructure:

```mermaid
flowchart TD
  Routes["app/**/page.tsx, layout.tsx"] --> FeatureUI["feature/_components/"]
  FeatureUI --> FeatureLib["feature/_lib/"]
  FeatureUI --> SharedUI["app/components/ (ui, providers, dashboard)"]
  FeatureLib --> Lib["lib/ (api, auth, domain, export, storage, streaming)"]
  SharedUI --> Lib
  SharedUI --> Context["app/context/"]
  Lib --> Types["types/"]
  FeatureLib --> Types
```

## Rules

1. **Cross-feature reuse**: Never import private `_components/` or `_lib/`
   directly from an unrelated feature unless deliberately shared (existing
   exceptions such as DeepSpace reusing Grounded Query's `CodeBlock` or rich
   blocks should eventually be promoted to `app/components/`).
2. **`lib/` stays UI-free**: Modules in `lib/` must not import React
   components from `app/components/` or route folders.
3. **Browser-safe imports**: Never import Node-only modules (`fs`, `child_process`)
   or server SDKs (`@aws-sdk/client-s3`) into client components.
4. **Alias vs relative paths**:
   - Use `@/` (`@/* -> ./*` in `tsconfig.json`) for cross-directory imports
     (e.g., `@/lib/api`, `@/app/components/ui/feedback/AverQelLoading`).
   - Use relative imports (`./...`, `../...`) within the same feature folder
     or split submodule directory (e.g., `./thread/thread-types`).
5. **Preserve public entry points when splitting**: When decomposing a large
   file (`deepspace-thread.ts`), keep the original module as a thin re-export
   barrel so callers and tests remain stable during incremental refactors.
6. **Barrel hygiene**: Avoid massive catch-all `index.ts` files inside
   `app/components/` that defeat tree-shaking or force client boundaries across
   unrelated components.

## Root Files Kept Stable for Tooling

- `lib/api.ts` — Primary HTTP/auth client used across the entire app
- `lib/content-security-policy.ts` — Imported directly by `next.config.ts`
- `lib/empty-module.ts` — Turbopack alias target in `next.config.ts`
- `lib/index.ts` — Package-level entry export
