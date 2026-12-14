# AverQel coding-agent instructions

This file is the shared project policy for coding agents. The detailed
plan-first, critical-review, test, documentation, and pre-push standards are in
[`AGENT_ENGINEERING_STANDARD.md`](AGENT_ENGINEERING_STANDARD.md). Read that
standard before implementation work, plus any more-specific instructions in
the working directory.

## Protect the working tree and running systems

- Before editing, inspect `git status` and the relevant diff. Preserve existing
  user changes, including untracked files. Do not reset, clean, stash, or
  overwrite work you did not create.
- Keep changes focused. Do not reformat unrelated files or run whole-repository
  format commands as a shortcut. In particular, `pnpm --dir frontend format`
  writes across the frontend.
- Before coding, present a plan that identifies the goal, current behavior,
  exact affected paths and interfaces, risks/non-break requirements, tests,
  and docs. Then proceed without waiting for routine approval. See the standard
  for the full planning and critical-review checklist.
- Never point tests at active development, staging, or production services.
  Database-backed tests are disabled unless an explicitly disposable local
  test database, cache, and object store are provisioned. Database-free
  backend tests may run with `pytest -m unit_no_db`.
- Frontend browser tests use `pnpm --dir frontend e2e`;
  external browser targets require an explicitly disposable target and the
  documented opt-in in `backend/docs/security/isolated-test-runs.md`.
- Do not reset or migrate an active database, flush active Redis or object
  storage, restart/reload active services, deploy, or trigger a release unless
  the user explicitly asks for that operation in the current task.
- Do not commit, push, publish, or create a release unless explicitly asked.
  Do not expose secrets in output, logs, prompts, or generated files.

## Project boundaries

- `backend/` is the local Python API runtime. `frontend/` is the shared Next.js
  interface. `applications/desktop/` packages them in one Electron shell.
- AverQel Kinesis is the standalone local desktop application. Desktop builds
  bundle its Electron shell, static frontend, and local Python API runtime; they
  must not bundle, launch, or record a NeoSIS runtime. The packaged app must
  start its local API without Docker or a separately managed server.
- Desktop release builds cover Linux `.deb`, `.rpm`, and AppImage and unsigned
  Windows `.exe` installers, each on x64 and ARM64. The official Release
  Please workflow opens and updates a release PR on every push to `main`.
  Merging that PR creates the tag and the GitHub release with generated
  notes. The manual Desktop packages workflow builds installers from the
  latest release tag and attaches them to that release. See
  [release operations](.github/RELEASE_SECURITY.md).
- Preserve tenant isolation, authentication and authorization boundaries,
  encrypted credentials, API compatibility, and existing security controls.
  Treat migrations, data deletion, and changes to release/deploy workflows as
  high-impact work and inspect their full effects before making them.

## Implementation and verification

- The DeepSpace manual is in `backend/docs/deepspace/`: one numbered chapter
  per subject, each with the use case, why it matters, how it works, and what
  to watch for. Read the chapter for the area you are changing before you
  change it, and update it in the same change when the behaviour moves. The
  table of contents is `backend/docs/deepspace/README.md`.
- Read the relevant code, tests, and documentation before changing behavior.
  Every changed behavior or logic path needs appropriate focused tests. Review
  documentation impact on every implementation and update applicable docs in
  the same change. Use `production-change` for every implementation and
  `documentation-impact` after it.
- Run the checks that cover the changed paths. Use the current commands in
  `CONTRIBUTING.md`, `README.md`, and `backend/docs/platform/03-testing.md`.
  `.github/workflows/ci.yml` is the general pull-request CI workflow for PRs
  targeting `main`; the Desktop packages workflow is separate and handles
  packaging and attaching installers to the latest release. Run applicable local gates and distinguish local
  results from hosted CI results.
- Before a user-authorized push, use the `quality-gates` skill and run the full
  pre-commit and workflow validation required by the standard. After pushing,
  inspect GitHub Actions for that exact commit and address any checks that ran.
- Never describe checks as passing unless they were run and passed. Report
  failures, skipped tests, checks not run, and any environmental limits
  explicitly. Investigate unexpected skips; do not hide them or remove
  assertions merely to make a run green.
- Review `git diff` after tools that can modify files. Stage or report only the
  changes relevant to the task; preserve unrelated work already in the tree.
- Explain what changed and give the exact verification evidence in the final
  update. Do not claim that local tests prove a deployment is healthy.
- Use `safe-testing` for test selection and isolation, `quality-gates` before
  readiness or push reports, and `desktop-release` for desktop package or
  release workflow work.
