# Frontend unit tests

Vitest discovers `*.test.ts` and `*.test.tsx` recursively under this directory.
Keep test modules in the folder matching the product area they cover rather
than adding files at this root.

## Folder ownership

| Folder           | Tests for                                                                          |
| ---------------- | ---------------------------------------------------------------------------------- |
| `auth/`          | Authentication, sessions, and Codex login                                          |
| `automation/`    | Automation schedule UI                                                             |
| `branding/`      | AverQel and DeepSpace brand assets and notices                                     |
| `dashboard/`     | Dashboard layout, chat, feedback, status, and observability                        |
| `deepspace/`     | DeepSpace agents, composer, conversation, runtime, streaming, tools, and workspace |
| `documentation/` | Documentation navigation, MCP guidance, and DeepSpace manual rendering             |
| `documents/`     | Document organization and preview                                                  |
| `integrations/`  | API URL handling, Composio, and export integrations                                |
| `mcp/`           | MCP connections, pages, providers, marketplace, and permissions                    |
| `notifications/` | Notification center and preferences                                                |
| `onboarding/`    | Welcome and provider setup flows                                                   |
| `platform/`      | Desktop and Electron integration behavior                                          |
| `providers/`     | Provider forms, assignments, models, runtime, and security                         |
| `query/`         | Query composer, data, rendering, streaming, and thread state                       |
| `security/`      | Frontend security behavior                                                         |
| `settings/`      | General, plan, profile, and storage settings                                       |
| `ui/`            | Shared controls, overlays, charts, notifications, and Markdown                     |
| `support/`       | Shared fixtures used by multiple test modules                                      |

Use the `@/` alias for imports from the frontend source tree so moving a test
between these folders does not change its application imports. Put shared test
fixtures in `support/` and import them through `@/tests/support/`.

Browser end-to-end tests remain in `frontend/e2e/` and use Playwright. The
colocated query Markdown unit test remains next to its implementation under
`frontend/app/dashboard/query/_lib/`.
