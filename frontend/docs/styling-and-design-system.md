# Styling & Design System

## Modular CSS Architecture

`app/globals.css` is an ordered `@import` manifest. Exact import order is
critical for CSS cascade specificity in Tailwind v4:

1. `tailwindcss`, `@custom-variant dark (&:where(.dark, .dark *));`
2. Vendor CSS (`katex`, `@xterm/xterm`) and `app/dashboard/deepspace/animations.css`
3. `app/styles/tokens-and-utilities.css` — Theme variables, `@theme inline`, `@layer utilities`
4. `app/styles/base-and-components.css` — Base styles, sliders, scrollbars, animations
5. `app/styles/branding-and-auth.css` — AverQel/Kinesis lockup, Qel Connect mark, auth screens
6. `app/styles/composer-and-streaming.css` — Composer popovers, streaming, cards, dialogs
7. `app/styles/themes/light-theme-and-forms.css` — Light-theme harmonization, buttons, inputs, selects
8. `app/styles/settings-ui.css` — Settings cards, toggles, status dots, shimmers, metrics
9. `app/styles/themes/dashboard-light-and-mcp.css` — Dashboard, MCP, Documents, Query light surfaces
10. `app/styles/themes/light-hierarchy-and-overlays.css` — Global light hierarchy, diagnostics, model menu
11. `app/styles/loader-and-theme-wave.css` — Six-layer loader and light/dark wave transition

When adding styles:

- Prefer Tailwind utility classes inside components first.
- Place global/cascade overrides in the matching partial under `app/styles/`.
- Never reorder `@import` lines in `app/globals.css` without visually checking
  both light and dark themes.
- Avoid running `pnpm format` blindly across the whole repo; format only the
  files you touch.

## Shared UI Primitives (`app/components/ui/`)

- `brand/` — Product logos, marks, and wordmarks
- `feedback/` — Loaders, empty states, skeletons
- `overlays/` — Tooltips, dialog hosts, confirmation modals, context menus
- `navigation/` — Breadcrumbs, section headers, side panel shell, selects, tabs
- `data-display/` — Rich widget cards, tables, charts, knowledge graph viewer

## Motion & Accessibility

- Honor `prefers-reduced-motion: reduce` for streaming, loaders, and panel
  enter/exit animations.
- Keep focus outlines and high-contrast text semantics in both light and dark
  modes (especially error states, dialogs, and form controls).
