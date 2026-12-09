# Testing the backend safely

Use database-free tests for normal code changes. Database-backed and live-provider tests run only against isolated, disposable services.

## Database-free tests

From the repository root, run:

```bash
cd backend
pytest -m unit_no_db
```

`unit_no_db` tests use fake or in-memory dependencies. The test bootstrap replaces inherited database, Redis, and object-store URLs with unreachable test-only hosts unless the isolated external-service opt-in is set. Do not remove that protection to make a test pass.

The Alembic revision graph check runs in this database-free suite. Migration
filenames use `YYYYMMDD_NNNN_description.py`; renaming a file must preserve its
`revision` and `down_revision` values because databases record revision IDs,
not source filenames.

For retrieval quality and local Documents Hub throughput on a public corpus,
use the separate [single-user benchmark suite](../../../benchmarks/README.md).
It uses a disposable SQLite database and local storage and is not part of the
unit test suite or a substitute for backend tests.

The packaged desktop runtime initializes its local SQLite schema with
`Base.metadata.create_all` and an additive schema-repair pass. Focused
`unit_no_db` tests cover that repair using in-memory SQLite, including newly
added DeepSpace goal fields and indexes while preserving existing rows. The
repair also resolves duplicate session-event sequence values only in affected
conversations and adds a unique `(conversation_id, seq)` index. Do not point
Alembic at a user's `~/.averqel-harness/db/knowledge.db`: desktop SQLite
databases are not Alembic-versioned, and replaying the full migration history
can collide with their existing tables.

Run the frontend checks separately:

```bash
pnpm --dir frontend lint
pnpm --dir frontend test
pnpm --dir frontend build
```

## Database-backed tests

Database-backed tests require separately provisioned, disposable PostgreSQL,
Redis, and MinIO services on loopback. The fixture validates the service
addresses and refuses databases not suffixed `_test`, Redis database 0, or
buckets without a `-test`/`_test` suffix. Set the test URLs documented in
[`isolated-test-runs.md`](../security/isolated-test-runs.md), then run from
`backend/`:

```bash
AVERQEL_TEST_ISOLATED_RUN=external pytest -m 'db and not e2e'
```

Coverage can be collected with:

```bash
AVERQEL_TEST_ISOLATED_RUN=external COVERAGE_FILE=/tmp/deepspace.coverage \
  pytest -m 'db and not e2e' --cov=app --cov-branch --cov-report=term-missing
```

Do not configure tests with active development, staging, or production
credentials or services. The checkout no longer provides container-based
deployment or test tooling. Database-free tests remain the normal local path.

The backend quality gates can be run from `backend/` with:

```bash
bash ../.github/scripts/run-backend-gate.sh ruff
bash ../.github/scripts/run-backend-gate.sh black
bash ../.github/scripts/run-backend-gate.sh mypy
bash ../.github/scripts/run-backend-gate.sh bandit
bash ../.github/scripts/run-backend-gate.sh pip-audit
bash ../.github/scripts/run-backend-gate.sh safety
bash ../.github/scripts/run-backend-gate.sh pytest
```

The mypy gate scans the application source tree and excludes generated build
outputs, Alembic revision files, and operational scripts. This keeps the
reported type baseline focused on maintained application code; generated
artifacts are covered by their build and smoke checks instead.

The `ruff-fix` and `black-format` gates modify files. Run them only when those edits are intended, then inspect the full diff.

## Pull-request CI

`.github/workflows/ci.yml` is the required pull-request gate for `main`. Its
`CI Passed` aggregate check requires all applicable jobs to succeed:

| Job | Coverage | Isolation |
| --- | --- | --- |
| Workflow and repository hygiene | Actionlint and patch whitespace | GitHub-hosted runner |
| Backend quality | Ruff, Black, mypy, Bandit, `pip-audit`, and the complete `unit_no_db` suite | No application services or database |
| Frontend quality | lint, Vitest, production build, and production dependency audit | GitHub-hosted runner |
| Browser end-to-end | Playwright browser suite | Loopback-only app and closed API sink |
| Electron desktop shell | Electron process and routing tests | GitHub-hosted Linux runner |
| Packaged local backend | Frozen backend build and readiness/OpenAPI/SQLite smoke | Temporary local home and loopback port |
| Windows native runtime | Real PTY and process containment test on x64 and ARM64 | Native Windows runners |
| Native Office and PDF | LibreOffice and Poppler conversion workflow | GitHub-hosted Linux runner |
| Dependency review | Changed dependency vulnerability review | Pull requests; no repository write permission |

Dependency Review requires the repository dependency graph to be enabled.
When unavailable, this job fails and must be fixed by enabling the graph or
configuring a supported alternative; it is not silently treated as a pass.
Python and frontend dependency audits run as separate blocking checks.

The workflow cancels superseded runs for the same pull request, uses read-only
repository permissions, and only tests the checkout with isolated/local
fixtures. It does not connect to development, staging, or production services.
Configure `CI Passed` as the required branch-protection status. Tool-calling
fixture replay remains outside hosted CI until reviewed baselines are available;
its absence is not evidence that replay scenarios passed.

## Native process and terminal tests

The Windows native runtime jobs in CI run a real pywinpty input/output round
trip on Windows x64 and a Windows ARM64 host using x64 Python. Run the
native Windows PTY test locally from `backend/` with:

```powershell
python -m pytest -o addopts="" tests/platform/windows/native_windows_terminal_pty.py
```

The Windows test starts the real contained PTY host, verifies interactive
input/output, waits for the child to exit, and checks that its Job Object is
released. It is marked `unit_no_db`: it uses a temporary workspace and a local
child process, and does not need PostgreSQL, Redis, or MinIO. The mocked
Windows unit tests can also run on other operating systems; they do not replace
this native Windows check.

## Live provider tests

Live-provider tests are opt-in. Set `AVERQEL_LIVE_PROVIDER_TYPE`,
`AVERQEL_LIVE_BASE_URL`, and `AVERQEL_LIVE_MODEL`; the second model and API key
are optional. Run the focused tests directly with pytest, and use only a
disposable or explicitly approved provider endpoint. Keep credentials in the
environment.

## Native Office runtime test

This explicit integration test calls the real `office_process` tool. It needs
Python dependencies from `requirements.txt`, LibreOffice, and Poppler's
`pdftoppm`; all generated files stay under pytest's temporary directory:

```bash
sudo apt-get install -y libreoffice poppler-utils
cd backend
python -m pytest -o addopts="" tests/platform/office/native_office_runtime.py
```

PR CI runs the Office test on Linux x64. The desktop package workflow verifies
the runtime manifest, smoke-tests the local API, and checks that the packaged
app opens and starts its bundled backend on each release target. The verifier
command is `averqel-backend --verify-runtime-manifest`.

The packaged backend smoke test also exercises SQLite startup on each native
runner. Python builds can omit optional `sqlite3.Connection` methods such as
`enable_load_extension`; SQLite connection setup must keep working when those
optional APIs are unavailable.

## Before reporting a result

Record the exact command and whether it passed, failed, or was skipped. A database-free pass does not verify database migrations, external integrations, or browser workflows. Never describe a partial run as the full suite.

Related: [isolated test runs](../security/isolated-test-runs.md), [tenant scope](01-tenant-scope.md), and the [DeepSpace manual](../deepspace/README.md).
