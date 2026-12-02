# AverQel contributor and release quick reference

This page is a short command and workflow guide. It follows the repository's
current protected-branch, manual-release, and manual-deployment setup. The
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
```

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

For manual artifact builds, run **Actions → Desktop build and release** and
select the platform and architecture. Manual runs upload workflow artifacts;
they do not publish a GitHub Release. A validated non-`v0.*` stable version tag
triggers the full native build and release workflow when its required signing
credentials are configured. `v0.*` tags are reserved for source-only semantic
releases.

For source-only semantic releases after merging to `main`, use
**Actions → Source semantic release**. Run `preview`, inspect the calculated
version, then run `publish` when the release is intended. It creates a `v0.*`
tag and a GitHub Release with GitHub-generated source ZIP and tarball; it does
not build installers. See [release details](.github/RELEASE_SECURITY.md).

## Local desktop product

AverQel Kinesis is shipped as a locally installed Electron application. This
quick reference covers local development and desktop artifacts; VPS deployment
is a separate operational path. Desktop build and artifact checks run through
the desktop GitHub Actions workflow.

## Desktop development

The root launcher starts the local frontend, backend, and Electron shell with
loopback URLs:

```bash
node scripts/electron.mjs dev
```

Desktop packaging instructions are in
[`applications/desktop/README.md`](applications/desktop/README.md).
