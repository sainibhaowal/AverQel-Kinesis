# Built-in Zero-Broker Knowledge Sources

Kinesis ships six built-in, zero-broker connectors that ingest external knowledge directly into Documents Hub without requiring a Composio API key or external worker containers.

## Supported Sources

| Slug | Name | Transport / Access | Encrypted Credentials | Key Config Options |
|---|---|---|---|---|
| `web-crawler` | Web Crawler | SSRF-safe HTTP(S) BFS + optional Playwright SPA | None | `url`, `max_depth` (`0`–`3`, default `1`), `max_pages` (`1`–`50`, default `20`), `same_origin_only`, `allowed_domains`, `include_patterns`, `exclude_patterns`, `respect_robots_txt`, `render_js` (`auto` \| `never` \| `always`) |
| `git-repo` | Git Repositories | GitHub, GitLab, and Gitea REST APIs | Optional `access_token` | `provider` (`github` \| `gitlab` \| `gitea`), `repo_url`, `branch`, `base_url`, `include_extensions`, `exclude_paths`, `max_files` (`1`–`250`, default `80`) |
| `youtube-transcript` | YouTube Transcripts | Public YouTube watch + caption tracks | None | `url` (`youtube.com/watch`, `youtu.be`, `shorts`, `live`), `languages`, `include_timestamps` |
| `obsidian-vault` | Obsidian Vault | Local filesystem (`.md` + YAML frontmatter) | None | `vault_path`, `exclude_folders` (default `.obsidian`, `.trash`, `.git`), `max_notes` (`1`–`1000`, default `200`), `include_frontmatter` |
| `confluence` | Confluence | Atlassian Cloud & Server REST API | `api_token` | `base_url`, `space_key`, `email` (Cloud Basic auth), `max_pages` (`1`–`200`, default `50`) |
| `paperless-ngx` | Paperless-ngx | Paperless-ngx REST API | `api_token` | `base_url`, `query`, `max_documents` (`1`–`200`, default `50`) |

## Architecture & Security

```mermaid
flowchart TD
    UI[Documents Hub Sources Dialog] --> API[/api/v1/integrations and /connectors/]
    API --> SEED[ensure_builtin_integrations]
    API --> CRYPTO[ConnectorSecretCrypto with tenant AAD]
    API --> ORCH[ConnectorOrchestrator]
    ORCH --> WEB[WebConnector: SSRF-safe BFS + Playwright SPA]
    ORCH --> GIT[GitRepoConnector: GitHub, GitLab, Gitea]
    ORCH --> YT[YouTubeConnector: Captions & Transcripts]
    ORCH --> OBS[ObsidianConnector: Vault & Wikilinks]
    ORCH --> CONF[ConfluenceConnector: Cloud/Server REST]
    ORCH --> PPL[PaperlessConnector: Archive REST]
    WEB --> INGEST[IngestionService -> Documents Hub]
    GIT --> INGEST
    YT --> INGEST
    OBS --> INGEST
    CONF --> INGEST
    PPL --> INGEST
```

1. **Global Registry Seeding:** `ensure_builtin_integrations()` in `backend/app/integrations/services/builtin/catalog.py` idempotently registers all six sources in `integrations` whenever `GET /api/v1/integrations` is called.
2. **Encrypted Credentials:** Any `credentials` supplied to `POST /api/v1/integrations/connectors` are encrypted at rest with `ConnectorSecretCrypto` bound to the tenant ID as AAD.
3. **SSRF & Filesystem Boundaries:**
   * All remote HTTP(S) connectors validate URLs and redirect hops against private, loopback, link-local, metadata (`169.254.169.254`), and reserved IP ranges, and disallow embedded credentials.
   * `WebConnector` caps streamed page bodies at 2 MiB and restricts `Content-Type` to text/HTML/Markdown/XML.
   * `ObsidianConnector` resolves the vault root with `Path.resolve()` and skips any symlink escaping outside the vault directory.
4. **Idempotent Sync & Ingestion:** Each connector computes a SHA-256 `hash` over its compiled Markdown payload and returns `status: "skipped"` when `last_content_hash` is unchanged. New or changed payloads are ingested through `ConnectorOrchestrator` -> `IngestionService.upload_document()`.

## Using Built-in Sources in Documents Hub

1. Open **Dashboard → Documents Hub** (`/dashboard/documents`).
2. Click **Sources** in the header bar to open the **Built-in Knowledge Sources** dialog.
3. Select a source, fill in its configuration and optional encrypted token, choose a schedule (`manual`, `hourly`, `daily`, `weekly`), and click **Connect Source**.
4. Use **Check health** or **Sync** on any connected source to test connectivity or trigger immediate ingestion into Documents Hub.
