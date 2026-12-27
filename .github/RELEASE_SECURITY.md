# Desktop release operations

Releases are created only by the official Release Please workflow
(`.github/workflows/release-please.yml`, using the pinned
[`googleapis/release-please-action`](https://github.com/googleapis/release-please-action)
v4.4.1 in manifest mode with the `simple` strategy from
`release-please-config.json`). There is no separate release-build workflow
and no draft-release step. Merging the Release Please PR creates the
`vX.Y.Z` tag and the published GitHub release, with Release Please's
generated changelog section as the release notes. Installers are attached to
that release only when the Desktop packages workflow is run manually (see
below); it builds from the latest release tag and attaches all eight
installers plus the source zip/tar.gz, release-manifest.json, and
SHA256SUMS to that release.

| Platform | Architectures | Packages (manual Desktop packages workflow only) |
| --- | --- | --- |
| Linux | x64 (AMD64), ARM64 | DEB, RPM, AppImage |
| Windows | x64, ARM64 | Unsigned NSIS EXE |

## Repository setup

Require the GitHub Actions **CI Passed** check on `main`, require pull-request
review, and enable the dependency graph for dependency review. In repository
Settings → Actions → General, allow GitHub Actions to create pull requests.
The workflow uses the default `GITHUB_TOKEN`. GitHub places checks triggered
by a pull request opened with `GITHUB_TOKEN` into an approval-required state;
a maintainer must approve those CI checks in the release PR before they can
run. Full CI jobs are intentionally skipped on Release Please PRs
(`release-please--*` branches) and on the merge push that publishes the
release, because the source PRs already ran the full suite; only the
lightweight **CI Passed** aggregator runs and passes via an explicit Release
Please exemption. See [GitHub's `GITHUB_TOKEN` workflow documentation](https://docs.github.com/en/actions/concepts/security/github_token#when-github_token-triggers-workflow-runs).
Do not grant the workflow a branch-protection bypass.

The `simple` strategy tracks the version in `version/version.txt` (currently
`1.0.2`, matching the existing `v1.0.2` tag) and writes release notes to
`version/CHANGELOG.md`, as configured in `release-please-config.json`.
Historical records through `v1.0.2` remain in the same `version/` folder.
The config sets `bootstrap-sha` to the `v1.0.2` commit (`c91bed88…`) so the
first Release Please run only considers commits after `v1.0.2` (features, no
breaking changes — first proposed version `1.1.0`); Release Please ignores it
after the first release PR is merged.
Desktop `package.json`/`pyproject.toml` versions are bumped in the same PR
via `extra-files` entries in the config.

Use Conventional Commit squash titles. `feat:` selects a minor version;
`fix:` and other changes select a patch version; a `!` after the type or a
`BREAKING CHANGE:` body selects a major version. These are Release Please's
official defaults; no custom release labels are read, and PR body sections are
not parsed.

## Prepare, review, and publish

1. Merge Conventional Commit changes to `main` (CI runs only on pull requests
   targeting `main`, never on pushes or Release Please PRs). When you are
   ready to cut a release, manually run **Actions → release-please**
   (`release-please.yml`); it opens or updates a release PR (for example
   `chore(main): release 1.1.0`) containing the new `version/CHANGELOG.md`
   section, the `version/version.txt` bump, and a generated
   `version/vX.Y.Z.md` copy of that section (added to the same PR by
   `.github/scripts/release-version-file.py`). It does not build packages.
2. Review the generated changelog section and merge the PR under the normal
   branch rules (review and the required **CI Passed** check, which passes by
   the Release Please exemption above). The merge itself — with no further
   workflow — creates the tag and the published GitHub release, initially
   without installer assets.
3. For installers, manually run **Actions → Desktop packages**
   (`desktop-release.yml`) whenever needed after a release is published. It
   resolves the latest published `vX.Y.Z` release tag, builds all four native
   targets from that exact tag (so the application version inside the bundle
   equals the release version), installs and launches each package as a smoke
   check, uploads one workflow artifact per target (retained 7 days), and
   finally attaches all eight installers plus the exact-tag source zip and
   tar.gz, `release-manifest.json`, and `SHA256SUMS` (12 files, checksum-
   verified before upload) to that GitHub release. Running it
   again re-attaches to the current latest release, overwriting its installer
   assets. Windows ARM64 uses native Electron and an
   x64 Python backend under Windows emulation; Windows installers are
   unsigned, and Windows security policy can warn or block them. Neither
   workflow deploys a VPS.

## Failure handling

If the generated release PR is wrong, do not merge it; push corrections to
`main` and Release Please updates the PR. If a bad release was already
published by merging, revert the version bump and changelog entry, delete the
tag and GitHub release manually, and let Release Please prepare the corrected
version on the next push. If a Desktop packages run fails, fix the cause and
run it manually again; it rebuilds from the then-latest release tag and
re-attaches its installers.

## Packaging qualification

The package checks launch each application, verify the local loopback API
health response, and check shutdown. Linux RPM tests install on the Ubuntu
runner with dependency resolution disabled. AppImage tests run the extracted
payload under Xvfb. Qualify RPM dependency resolution on a supported RPM
distribution and AppImage launcher compatibility on target systems before
broad distribution.
