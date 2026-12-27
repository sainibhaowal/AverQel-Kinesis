# Security & Desktop Packaging Boundaries

## Content Security Policy (CSP)

- Source of truth: `lib/content-security-policy.ts`
  - `CONTENT_SECURITY_POLICY_HEADER` (production)
  - `DEVELOPMENT_CONTENT_SECURITY_POLICY_HEADER` (local dev)
- In standard server mode, `next.config.ts` attaches CSP and
  `X-Content-Type-Options: nosniff` to `/(.*)`.
- In desktop static export mode (`BUILD_TARGET=desktop`), Next.js cannot attach
  HTTP response headers. The Electron loopback server must serve the exact same
  security headers for packaged static assets.

## Rendering & Untrusted Content

- **Raw HTML stays disabled** in Markdown previews (DeepSpace Library and chat
  renderers) to prevent XSS.
- **Mermaid/SVG exports** sanitize external SVG resources and fail loudly with
  an inline error if the browser blocks PNG/PDF rasterization.
- **Code & diff previews** render syntax tokens as React elements rather than
  injecting unsanitized HTML strings.

## Credentials, Artifacts & Tenant Isolation

- Provider API keys and OAuth access/refresh tokens are submitted over
  authenticated backend endpoints and remain encrypted at rest on the backend.
  They are never returned to the browser, prompts, logs, or raw MCP events.
- Private DeepSpace media artifacts (images, audio, video) and Library files
  are fetched via authenticated API endpoints; the browser never receives
  object-storage credentials or raw provider URLs.
- `@aws-sdk/client-s3` is explicitly aliased to `lib/empty-module.ts` / `false`
  in `next.config.ts` to guarantee it never enters a client bundle.

## Desktop Packaging Rules

- Desktop builds bundle only the Electron shell, static frontend export, and
  local Python API runtime.
- No Docker or external managed server may be assumed at runtime.
- See [`../../applications/desktop/README.md`](../../applications/desktop/README.md)
  for packaging and verification details.
