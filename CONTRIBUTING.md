# Contributing to AverQel Kinesis

Thank you for improving AverQel Kinesis. Contributions must preserve tenant isolation,
credential privacy, reliable document processing, and the protected production
delivery path.

Agent-assisted work follows the repository's
[`AGENTS.md`](AGENTS.md) and detailed
[`AGENT_ENGINEERING_STANDARD.md`](AGENT_ENGINEERING_STANDARD.md). The standard
defines plan-first implementation, critical review, required tests,
documentation review, safe test isolation, and pre-push checks.

## Before changing code

1. Create a branch from the latest `main`:

   ```bash
   git switch main
   git pull --ff-only origin main
   git switch -c feat/short-description
   ```

2. Use a descriptive branch prefix such as `feat/`, `fix/`, `docs/`,
   `chore/`, or `security/`.
3. Read the relevant component guide and identify the tests that cover the
   change.
4. Never commit `.env*` files, tokens, private keys, model files, build
   outputs, `node_modules`, `.venv`, or `__pycache__` files.

## Plan, tests, and documentation

- Before implementation, inspect the existing behavior and working tree, then
  write a plan that names the goal, current state, affected files and
  interfaces, risks, non-break requirements, tests, and documentation. For
  routine changes, proceed after presenting the plan; it is not an approval
  gate.
- Add behavior-focused tests for new or changed logic and regression coverage
  for bug fixes. Choose unit, component, API/integration, migration, browser,
  or packaging tests according to the behavior being changed.
- Review documentation impact on every change. Update user help, API,
  configuration, security, testing, operator, or release docs in the same
  change when those details change. If no documentation edit is needed, record
  the reason in the completion report.
- Never use active databases or services for tests. Follow
  [`backend/docs/platform/03-testing.md`](backend/docs/platform/03-testing.md)
  and [`backend/docs/security/isolated-test-runs.md`](backend/docs/security/isolated-test-runs.md).

## Contribution terms

By submitting a contribution, you confirm that you have the right to submit
it and agree that it may be distributed under the [Apache License 2.0](LICENSE).
For code, documentation, media, and dependencies, verify that the source and
license permit the intended use and redistribution. Preserve required
attribution and notices, document new dependencies or material license changes
in the pull request, and ask maintainers when compatibility is unclear.

## Development rules

- Keep API changes tenant-scoped and authenticated.
- Keep OAuth secrets encrypted and out of logs, browser payloads, and prompts.
- Treat destructive actions as approval-gated operations.
- Preserve existing API contracts unless the pull request documents a
  deliberate migration.
- Update tests and documentation with behavior changes.
- Treat dependency upgrades as security-sensitive changes: update the lockfile,
  explain compatibility impact, and run the applicable audit and test checks.
- Do not edit VPS-owned files from the repository; production configuration
  belongs in `/opt/averqel/backend/.env.vps` and related operator-managed paths.

## Local verification

Install the backend Python 3.12 environment at `backend/.venv`, the locked
frontend and desktop dependencies, pre-commit, and Actionlint. Install the
local hooks after cloning:

```bash
python -m pip install pre-commit
pre-commit install
bash .github/scripts/install-pre-push-hook.sh
```

The pre-push hook checks each outgoing commit in a temporary Git worktree. It
runs the pre-commit checks, database-free backend tests, backend static and
dependency checks, frontend checks and build, Electron tests, and Actionlint.
GitHub `CI Passed` also covers browser E2E and native runtime checks. See
[testing guidance](backend/docs/platform/03-testing.md) and
[frontend engineering docs](frontend/docs/README.md).

## Pull requests and releases

- Use a concise Conventional Commit title for squash merges, such as
  `feat: add provider health summary`. Release Please reads those titles after
  merge to generate the `version/CHANGELOG.md` entry and version bump.
- Describe user-visible changes, verification, migrations, and operational
  impact. Resolve review conversations and wait for `CI Passed` before merge.
- Follow the [release guide](.github/RELEASE_SECURITY.md) to prepare and
  publish a release. **release-please** automatically opens or updates the
  release PR on pushes to `main`; merging it creates the tag and the published
  release with generated notes.

## Commit style

Use an imperative Conventional Commit style:

```text
feat(scope): add a user-visible capability
fix(scope): correct an observable failure
docs(scope): clarify an operational procedure
chore(scope): maintain tooling without product behavior changes
```

Breaking changes must be documented in the commit body with `BREAKING CHANGE:`
so Release Please version calculation can identify them.

Pull request titles are also required to use Conventional Commit format because
the automatic release calculation reads commit subjects. With squash merging,
GitHub uses the pull request title as the resulting commit subject. Use `feat:`
for a backward-compatible feature, `fix:` for a bug fix, and the appropriate
other conventional type for maintenance work. Mark a breaking change with `!`
in the title, for example `feat(api)!: remove the legacy endpoint`; this keeps
the breaking-change signal in the squash commit subject. Other conventional
types (for example `docs:` or `chore:`) produce a patch bump when merged to
`main`.
