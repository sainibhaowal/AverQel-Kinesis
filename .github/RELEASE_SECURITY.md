# Desktop release operations

AverQel Kinesis publishes one GitHub Release per stable version. The release
contains source ZIP and tar.gz assets, the matching versioned changelog, eight
installers, a release manifest, and `SHA256SUMS`. The manifest identifies the
exact release commit and records each downloadable asset's platform,
architecture, format, size, digest, and download URL.

| Platform | Architectures | Packages |
| --- | --- | --- |
| Linux | x64 (AMD64), ARM64 | DEB, RPM, AppImage |
| Windows | x64, ARM64 | Unsigned NSIS EXE |

Windows ARM64 uses native Electron and an x64 Python backend under Windows
emulation. Windows security policy can warn or block unsigned installers.
`SHA256SUMS` checks download integrity; it does not establish publisher
identity.

## Repository setup

Require the GitHub Actions **CI Passed** check on `main`, require pull-request
review, and enable the dependency graph for dependency review. In repository
Settings → Actions → General, allow GitHub Actions to create pull requests.
GitHub places checks triggered by a PR opened with `GITHUB_TOKEN` into an
approval-required state. A repository maintainer must approve those CI checks
in the PR before they can run. This is GitHub's token-trigger policy; see
[GitHub's `GITHUB_TOKEN` workflow documentation](https://docs.github.com/en/actions/concepts/security/github_token#when-github_token-triggers-workflow-runs).
Do not grant either release workflow a branch-protection bypass. Release
preparation only opens a PR. After that release PR is merged, the separate
Release Build starts automatically when `CI Passed` succeeds for the exact
merge commit. It also supports manual dispatch to retry a failed or interrupted
package build and never writes commits to protected `main`.

The release manifest pins the `v1.0.2` baseline commit (`c91bed882527342e5ed7743df25869882147005e`).
Preparation verifies that commit is present and reachable from `main`, so the
first generated release can work even if the historical `v1.0.2` tag is not
published on GitHub. Once a release is published, later runs use the matching
stable release tag. The workflow fails closed if the manifest is behind a
stable tag or the baseline cannot be verified.

Use Conventional Commit squash titles for merged PRs. `feat:` or `add:` selects
a minor version; `fix:`, `bugfix:`, `perf:`, and other changes select a patch
version; a `!` after the type or a `BREAKING CHANGE:` body selects a major
version. Release labels can refine the category and `release:feature` can
select a minor version. Supported labels are `release:breaking`,
`release:security`, `release:feature`, `release:bug-fix`,
`release:performance`, `release:improvement`, `release:build`,
`release:documentation`, and `release:dependencies`. Conventional title types
also map to Features, Fixes, Performance, Security, Desktop and Packaging,
Documentation, Dependencies, Improvements, or Maintenance when no matching
category label is present.

## Prepare, review, and publish

1. After the changes intended for a release are merged to `main`, run
   **Actions → Release Please → Run workflow** on `main`. This workflow only
   prepares release metadata and opens a PR; it does not build packages, create
   a tag, or publish a release.
2. The preparation workflow compares `main` with the release baseline and reads the
   merged PR titles, descriptions, labels, links, and complete commit range.
   It checks the standard release topics (summary, impact, highlights, features,
   improvements, fixes, security, performance, breaking changes, compatibility,
   upgrade notes, packages, documentation, operations, dependencies, maintenance,
   verification, limitations, and other changes), but writes a heading only
   when merged PRs provide content for it. Empty headings are omitted.
   Verification details use the **Testing and Verification** heading, and
   documentation and operations use their own headings. It creates
   `CHANGELOGS/vX.Y.Z.md`, updates desktop package versions and the release
   manifest, and regenerates `CHANGELOGS/CHANGELOG.md` as a links-only index.
   It opens a release PR containing those changes and displays the generated
   version file in the Actions run summary.
3. Review the release PR, especially whether each generated PR summary
   accurately represents its change and confirms every merged PR has enough
   release detail. Topics without information in PR descriptions are omitted
   from the changelog; no empty placeholder sections or invented claims are
   added. The release PR must pass the regular
   required checks and review before it is merged. Merging it stores the
   version file and version updates on `main`; the resulting successful `CI`
   push run automatically triggers Release Build for that exact merge commit.
   The workflow does not use an AI writer; the generated
   record is assembled from GitHub PR and commit metadata.
4. After the merged release PR's CI passes, **Release Build** starts
   automatically and resolves that exact release PR commit. It builds and
   smoke-tests every native target,
   validates all eight installers, archives the exact source commit as ZIP and
   tar.gz, copies the versioned changelog as a release asset, writes the release
   manifest and `SHA256SUMS`, verifies every digest,
   and then creates or resumes the draft release and publishes it. Its GitHub
   release notes are the contents of `CHANGELOGS/vX.Y.Z.md` verbatim. The same
   file is attached as `CHANGELOG-vX.Y.Z.md`; metadata and notes must agree on
   version and source commit.
5. Review the published release assets. Download the assets into one directory
   and run `sha256sum -c SHA256SUMS` there. This verifies the installers,
   changelog, and `release-manifest.json`; it does not hash `SHA256SUMS` itself.

The **Release Build** matrix is Linux x64 and ARM64 (DEB, RPM, AppImage) and
Windows x64 and ARM64 (EXE). The **Desktop packages** workflow remains
available for manual, non-publishing build artifacts. Neither workflow
deploys a VPS.

## Failure handling

If preparation fails, no release PR is opened. Resolve the reported issue and
run preparation again. If a release PR already exists, review or close it
before starting another preparation; the workflow will not replace its branch.

If CI fails, Release Build does not start. If a package check fails, no release
is published. Rerun **Release Build** manually for the same tag after the CI
run for that exact commit succeeds or after correcting the package failure. A
draft can be resumed only for its original source commit.
The workflow rejects an existing tag without a matching draft and never
overwrites a published release.

## Packaging qualification

The package checks launch each application, verify the local loopback API
health response, and check shutdown. Linux RPM tests install on the Ubuntu
runner with dependency resolution disabled. AppImage tests run the extracted
payload under Xvfb. Qualify RPM dependency resolution on a supported RPM
distribution and AppImage launcher compatibility on target systems before
broad distribution.
