<p align="center">
  <img src="docs/brand/averqel-readme-banner.svg" alt="AverQel Kinesis" width="100%" />
</p>

<p align="center">
  <a href="https://github.com/sainibhaowal/AverQel-Kinesis/releases">Desktop releases</a>
  · <a href=".github/RELEASE_SECURITY.md">Build and release details</a>
  · <a href="SUPPORT.md">Support</a>
  · <a href="SECURITY.md">Security policy</a>
</p>

# AverQel Kinesis

AverQel Kinesis is an open-source desktop workspace for chatting with AI models
and working with project files you choose. The desktop app packages an Electron
shell, the Next.js interface, and a local Python API. It runs on your computer;
you can connect local models or configure hosted providers and integrations.

## What it includes

- **DeepSpace:** chat with configured models and use available tools, workspaces,
  notes, and conversation history.
- **Provider connections:** connect local model runtimes such as Ollama or
  LM Studio, or configure supported hosted providers.
- **Project workspaces:** choose the folders the app works with; selected
  project files stay at their chosen paths.
- **MCP integrations:** connect supported MCP providers and apply the app's
  connection and tool policies.
- **Documents and structured content:** work with supported documents and view
  rich outputs such as charts, diagrams, and tables.

Feature availability depends on the provider, platform, and configuration.

Developers can run the isolated single-user Query and Documents Hub evaluation
suite against pinned Hugging Face BEIR corpora; see the
[benchmark guide](benchmarks/README.md) for setup, metrics, safety boundaries,
and reproducible commands.

Latest full-corpus retrieval results use the pinned NFCorpus test split, all
323 judged queries, local Qwen3 embedding and reranking models, and one local
user. Latency includes local embedding and reranking when applied.

| Retrieval mode | nDCG@5 | Recall@10 | Hit rate@10 | Query latency p50 / p95 |
|---|---:|---:|---:|---:|
| Keyword (FTS5) | 0.3526 | 0.1240 | 0.6378 | 2,768 / 3,489 ms |
| Semantic (Edge HNSW) | 0.3645 | 0.1289 | 0.6718 | 2,932 / 3,568 ms |
| Hybrid | **0.3854** | **0.1366** | **0.6873** | 3,034 / 4,093 ms |

These are retrieval metrics, not answer-quality or whole-system guarantees. See
the [full benchmark report](benchmarks/results/nfcorpus-full-20261206-real/report.md)
for corpus revisions, backend traces, all metrics, and limitations.

## How the desktop app works

```mermaid
flowchart LR
    User[You] --> Shell[Electron desktop shell]
    Shell --> UI[Next.js interface]
    Shell --> API[Local Python API on loopback]
    UI --> API
    API --> Local[App data under ~/.averqel-harness]
    API --> Workspace[Folders you select]
    API --> Providers[Local or hosted models and integrations]
```

The installed app starts and supervises its local API. Its database, logs,
secrets, caches, and app-managed model files are stored under
`~/.averqel-harness` by default. Selected project folders remain where you
chose them. See the [desktop guide](applications/desktop/README.md) for data
locations and platform-specific behavior.

Local storage does not mean every operation is offline or that content never
leaves the computer. Requests sent to a hosted model or external integration
are handled by that provider under its own terms. Web search requires network
access. DeepSpace session telemetry is disabled by default and can be
configured to export to operator-selected OpenTelemetry endpoints.

## Download and releases

Use the [GitHub Releases page](https://github.com/sainibhaowal/AverQel-Kinesis/releases)
to find published desktop installers. A desktop release supports these
formats and architectures:

| Platform | Architectures                  | Packages                 |
| -------- | ------------------------------ | ------------------------ |
| Linux    | x64, ARM64                     | `.deb`, `.rpm`, AppImage |
| Windows  | x64, ARM64                     | `.exe` installer         |
| macOS    | Intel x64, Apple Silicon ARM64 | `.dmg`                   |

The Windows ARM64 package uses an ARM64 Electron shell with an x64 Python
backend under Windows emulation. Read the [desktop packaging guide](applications/desktop/README.md)
for target details, requirements, and limitations.

The **Desktop build and release** GitHub Actions workflow can build selected
platforms and architectures as workflow artifacts. After a source semantic
release is published, run it on `main` with that release's tag and the default
`all` platform and architecture selections. It builds signed installers from
that exact tag and attaches them to the existing release page. It does not
create another tag or release. A manual run without a release tag still creates
workflow artifacts only. Pull request CI does not build the complete installer
matrix.

For a source-only release, run **Actions → Source semantic release** on
`main`: preview the next shared version, then publish it after merge. New
source-only and desktop releases continue the same `vMAJOR.MINOR.PATCH`
sequence from the highest existing stable tag with a major version of 1 or
greater. The legacy `v0.3.0` notes are retained as an archived alias for
`v1.0.2`. If canonical historical tag refs are missing, use the main-only
**Restore canonical historical release tags** workflow; do not push those tags
directly because that starts old desktop installer builds. This restores refs,
not historical GitHub Releases or assets.
Source-only releases provide categorized notes, GitHub-generated source ZIP
and tarball archives, and a downloadable version-specific Markdown changelog
without desktop installers. Publishing also opens a changelog pull request
that adds `CHANGELOGS/vX.Y.Z.md` and updates `CHANGELOGS/CHANGELOG.md`.
Merge that generated PR to save the versioned changelog in the repository. See
[release security and artifact boundaries](.github/RELEASE_SECURITY.md).
Each in-repository pull request automatically receives a categorized
changelog record on its branch. The record is saved under `CHANGELOGS/entries/`
when the PR merges; the source release uses those records in its release notes
and versioned changelog. Fork-based PRs need a branch in this repository for
the bot to write the record and run CI on the updated commit.

## Develop from source

The desktop development launcher starts the local API, frontend development
server, and Electron shell together. Use Node.js `22.12.0` or newer, pnpm
`10.28.2`, and Python `3.12`.

Install the JavaScript dependencies and Python backend dependencies:

```bash
corepack enable
corepack prepare pnpm@10.28.2 --activate
pnpm --dir frontend install --frozen-lockfile
pnpm --dir applications/desktop install --frozen-lockfile
```

Create the Python virtual environment. On macOS/Linux:

```bash
python3.12 -m venv backend/.venv
```

On Windows PowerShell:

```powershell
py -3.12 -m venv backend/.venv
```

Then install the backend requirements using the virtual environment's Python.
For macOS/Linux:

```bash
backend/.venv/bin/python -m pip install -r backend/requirements.txt -r backend/requirements-dev.txt
```

For Windows PowerShell:

```powershell
backend\.venv\Scripts\python.exe -m pip install -r backend/requirements.txt -r backend/requirements-dev.txt
```

Start the desktop development app from the repository root:

```bash
node scripts/electron.mjs dev
```

This starts local development services; it does not build a release installer.
For browser-only local development, `./start-local.sh all` starts the web app
and API. See [frontend development](frontend/README.md) and the
[desktop guide](applications/desktop/README.md) for additional details.

## Run checks

```bash
pnpm --dir frontend lint
pnpm --dir frontend test
pnpm --dir frontend build
pnpm --dir applications/desktop test
```

For database-free backend tests, activate the backend virtual environment and
run from `backend/`:

```bash
pytest -m unit_no_db
```

Read [Testing the backend safely](backend/docs/platform/03-testing.md) before
running database-backed or external-service tests. Never point tests at a live
development, staging, or production service.

## Repository layout

```text
applications/desktop/   Electron shell, packaging, and desktop tests
backend/                Local Python API and backend tests
frontend/               Next.js interface, browser tests, and unit tests
docs/                   Project artwork and diagrams
.github/workflows/      CI, desktop packaging, and source release workflows
```

## License and project identity

The project is licensed under the [Apache License 2.0](LICENSE). Third-party
packages retain their own licenses; [THIRD_PARTY_NOTICES.md](THIRD_PARTY_NOTICES.md)
contains the direct dependency inventory and attribution scope. The desktop
installer includes the project `LICENSE`, `NOTICE`, and this dependency
inventory; these do not replace notices required by individual packages. The
[trademark and brand policy](TRADEMARKS.md) covers use of AverQel Kinesis names
and marks.

MCP originated at Anthropic and was contributed to the Linux Foundation-hosted
[Agentic AI Foundation](https://www.linuxfoundation.org/press/linux-foundation-announces-the-formation-of-the-Agentic-ai-foundation)
in December 2025.
This project is independent and is not endorsed by the providers or projects
it integrates with.
