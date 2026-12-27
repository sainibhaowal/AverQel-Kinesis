# AverQel contributor and release quick reference

This page is a short command and workflow guide. It follows the repository's
current protected-branch and automatic-release setup. The
canonical contributor rules are in [`CONTRIBUTING.md`](CONTRIBUTING.md); the
release and deployment details are in [`README.md`](README.md) and the linked
GitHub Actions workflows.

## Work on a change

Start from an up-to-date checkout, create a branch, make the change, and run
the relevant checks:

```bash
git switch main
git pull --ff-only origin main
git switch -c docs/short-description

# Run checks that match the files you changed.
pnpm --dir frontend lint
pnpm --dir frontend test
pnpm --dir frontend exec tsc --noEmit
pnpm --dir frontend build
pnpm --dir frontend e2e:smoke
```

See [`frontend/docs/README.md`](frontend/docs/README.md) for frontend
architecture, module boundaries, styling, and testing conventions.

For backend changes, use the project virtual environment from `backend/`:

```bash
cd backend
./.venv/bin/ruff check app tests
./.venv/bin/pytest -m unit_no_db
```

This test command selects database-free tests. Do not run database-backed
tests unless the disposable services described in the testing guide are
provisioned.

Do not run formatting commands that rewrite unrelated files. Review
`git status --short` and the diff, then commit only the intended files:

```bash
git status --short
git diff --check
git diff
git add path/to/changed-file
git commit -m "docs: explain a product workflow"
git push -u origin docs/short-description
```

Open a pull request and wait for required review and CI. Do not push directly
to protected `main`.

## Build desktop artifacts or publish a release

Releases are automatic: pushes to `main`
open/update the **release-please** PR with the `version/CHANGELOG.md` entry and
version updates — review and merge it after required CI and review pass. This
preparation does not build or publish. Merging it creates the tag and the
published GitHub release with the generated notes. For installers, run
**Actions → Desktop packages** manually after a release; it builds from the
latest release tag and attaches all eight installers plus source archives,
release-manifest.json, and SHA256SUMS to that release. The
Windows installers are unsigned. See
[release details](.github/RELEASE_SECURITY.md).

## Local desktop product

AverQel Kinesis is shipped as a locally installed Electron application. This
quick reference covers local development and desktop artifacts; server deployment
is a separate operational path, and the desktop GitHub Actions workflow never
deploys a server.

## Desktop development

The root launcher starts the local frontend, backend, and Electron shell with
loopback URLs:

```bash
node scripts/electron.mjs dev
```

Desktop packaging instructions are in
[`applications/desktop/README.md`](applications/desktop/README.md).
