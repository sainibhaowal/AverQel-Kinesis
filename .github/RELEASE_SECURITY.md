# Release security and artifact boundaries

The desktop build workflow uses native runners for Linux, Windows, and macOS
targets. Manual runs without a release tag upload selected workflow artifacts
only. A manual run with an existing source release tag builds the full supported
matrix from that exact tag, verifies packages, and attaches signed installers
to the existing release page without creating another tag or release. A newly
pushed stable version tag also builds every supported target and publishes a
GitHub Release after package verification and signing. None starts a VPS
deployment.

The tag-triggered workflow validates the stable tag format, requires the tag
commit to be reachable from `main`, checks signing credentials, and verifies
the build and release assets. Repository rules should still restrict creation
of release tags to authorized maintainers.

## Restoring canonical historical release tags

If the canonical `v1.0.0`, `v1.0.1`, and `v1.0.2` refs are missing from GitHub,
run **Actions → Restore canonical historical release tags** from protected
`main`. The workflow is limited to those three reviewed tag-to-commit mappings,
checks that every target is reachable from `main`, and refuses to replace a
tag that points elsewhere. Before running it, add the repository secret
`CANONICAL_TAG_RESTORE_TOKEN` with a fine-grained token restricted to this
repository and the **Contents: write**, **Workflows: write**, and **Actions:
write** permissions. `GITHUB_TOKEN` cannot create refs to these historical
commits because they include workflow-file changes. The workflow checks that
**Desktop build and release** is active, disables only that workflow while it
creates missing annotated refs, then re-enables it. This prevents old installer
builds and release assets from being generated. The restore step re-enables the
desktop workflow after ordinary failures; if the run is forcibly cancelled or
cleanup fails, re-enable it from the Actions UI before retrying. Remove the
one-time repository secret after successful restoration. This does not create
historical GitHub Releases or assets. Do not push these historical tags from a
personal credential: that would trigger desktop release builds for old
versions.

After the workflow succeeds, run **Actions → Source semantic release** in
`preview` mode. With the canonical tags available, the expected next version is
`v1.0.3` and the previous tag is `v1.0.2`. Review that run before choosing
`publish`.

Pull requests use `.github/workflows/ci.yml` instead. The required `CI Passed`
check covers source quality, dependency audits, backend and frontend tests,
loopback browser E2E, Electron shell tests, and a Linux packaged-backend smoke
test, and reusable Windows native-runtime checks. It does not imply that every
native installer has been built; the release tag pipeline performs that full
six-target check.

## Source-only semantic releases

After a pull request is merged to `main`, run **Actions → Source semantic
release** with the `main` branch selected. Source-only and desktop releases
share one `vMAJOR.MINOR.PATCH` sequence. `preview` selects the highest reachable
nonzero-major tag to calculate the next patch version, then checks for
release-worthy Conventional Commits since the chronologically latest release
tag for the release notes. The legacy `v0.3.0` notes are retained in the
repository as an archived alias for `v1.0.2`. `feat:`, `fix:`,
`perf:`, `revert:`, `security:`, `remove:`, `deprecate:`, and breaking changes
increment the patch; docs-only and maintenance-only changes produce no
release. `publish` creates a source-only GitHub Release using an annotated next
shared version tag with an explicit GitHub Actions tagger and UTC timestamp.
The release preview renders categorized notes for its selected `main` commit.
A later publish run calculates and renders the notes again for the `main`
commit selected by that run, so review the publish run's summary before
treating its notes as final.

On an in-repository pull request, the trusted `Generate pull request changelog`
workflow creates or refreshes `CHANGELOGS/entries/pr-<number>.md` on that PR's
branch. It uses the PR title, non-placeholder Summary text, commit subjects,
release category, affected product areas, and the complete changed-file list.
It does not check out or execute PR code. After updating the branch, it
dispatches CI against that exact commit; `CI Passed` checks both the generated
record and the usual test gates. Merging the code PR saves its changelog record
to `main` at the same time. Source semantic release includes records for the
PRs in that release range, then opens a second protected-branch changelog PR
with `CHANGELOGS/vX.Y.Z.md` and an updated `CHANGELOGS/CHANGELOG.md` index.
Merge that generated PR to save the versioned changelog on `main`. The release
workflow checks that `main` has not advanced since its selected commit before
updating the index; if it has, rerun preview and publish against current `main`
so newer unreleased entries are preserved. Repository Actions settings must
allow the workflow token to create pull requests and dispatch CI.

The one-time PR that adds this automation cannot be processed by the new
workflow before that workflow is on `main`; CI recognizes this bootstrap case.
Automatic per-PR records begin with later PRs.

GitHub does not let the repository workflow commit to a fork branch with the
repository token. The automation reports this limitation and the required CI
check fails for fork-based PRs; use a branch in the repository to keep the
single-merge automatic changelog flow.

Each source release includes categorized notes, the detailed PR records,
GitHub-generated source ZIP and tarball archives, and a downloadable
`CHANGELOG-vX.Y.Z.md` asset. The workflow attaches only that Markdown file;
GitHub provides the ZIP and tarball automatically. It also opens the changelog
PR described above; merge it to update the repository copy and version index.
If the release succeeds but PR creation fails, the workflow summary reports
that the repository copy was not updated; the release asset remains attached.
It does not build desktop installers. Source releases use `GITHUB_TOKEN`, so
their tag does not automatically start the desktop build workflow. To add
installers later, manually run **Desktop build and release** on `main`, enter
the published tag in `Release tag`, and leave platform and architecture set to
`all`. The workflow verifies the existing source release and tag provenance,
builds the tag's commit, and attaches the complete signed installer set and
checksum manifest to that same release page. It updates the release title and
notes and marks the release latest. It refuses to overwrite a release that
already has desktop assets.
Source releases are not marked as
latest, which preserves the latest desktop download link. A later desktop
release advances the same version sequence.

## Release-note categories and pull-request titles

GitHub generates the change list from merged pull requests between the current
tag and the previous tag. `.github/release.yml` groups the PRs by labels. The
`Classify pull request for release notes` workflow applies one category label
from the Conventional Commit PR title and adds a breaking-change label when the
title uses `!` or the PR body contains a `BREAKING CHANGE:` marker. The CI
`Pull request title` check enforces the title format used for both release
version calculation and release-note grouping. Immediately before generating
release notes, the workflow reconciles labels for every merged PR in the exact
tag range, including older PRs that predate automatic labeling.

Categories include Breaking Changes, Removed, Deprecations, optional
Highlights, New Features, Improvements, Bug Fixes, Security, Performance,
Documentation, Dependencies, Build and Release, Maintenance, and Other Changes.
Use Conventional Commit types `remove:` and `deprecate:` for the dedicated
removal and deprecation categories. Maintainers can apply `release:highlight`
to a notable PR. GitHub's categorized PR list, generated per-PR detail records,
and the full comparison link make the source notes traceable to merged work.

The generated PR entry is part of the code PR, so ordinary branch protection,
human review, and `CI Passed` cover both changes in one merge. The workflow
dispatches CI against the changelog-updated commit because GitHub suppresses
most workflow runs caused by `GITHUB_TOKEN` branch updates. Because the
workflow uses `pull_request` (restricted to in-repository branches), it avoids
public-repository `pull_request_target` restrictions while still keeping fork
PRs unprivileged; the token only needs permission to update in-repository PR
branches and dispatch CI, and never writes directly to protected `main`.
Review GitHub's [token event rules](https://docs.github.com/en/actions/concepts/security/github_token).

## Desktop release notes and assets

A validated nonzero-major desktop tag generates notes from merged PRs since the
previous desktop tag, attaches `CHANGELOG-vX.Y.Z.md`, and publishes the
verified Linux, Windows, and macOS installers plus `release-manifest.json`.
That manifest contains version-specific download URLs and SHA-256 checksums for
the stable Linux x64 `.deb` and Windows x64 `.exe` assets. The release page
states that remaining platform/architecture packages are attached there; it
does not claim checksums for files the manifest does not cover. A reviewed
changelog PR updates `CHANGELOGS/` and the index after publication.

## Desktop release contents

| Item                 | Release behavior                                                                                                                         |
| -------------------- | ---------------------------------------------------------------------------------------------------------------------------------------- |
| Linux                | Six separate workflow artifacts: x64 and ARM64 each have an independent `.deb`, `.rpm`, and `.AppImage` download                         |
| Windows              | Separate x64 and ARM64 `.exe` workflow artifacts                                                                                         |
| macOS                | Separate x64 and ARM64 `.dmg` workflow artifacts                                                                                         |
| Electron package     | Kinesis shell, static frontend, and frozen local FastAPI/Python runtime; no NeoSIS runtime or second Electron application                |
| Installer size       | Includes local API and machine-learning dependencies; inspect built artifacts rather than applying the old 160 MiB frontend-only ceiling |
| Signing              | Artifact-only manual builds are unsigned; release builds require Windows signing and macOS signing/notarization secrets                    |
| Build workflow       | Manual artifact builds; manual existing-release attachment or pushed-tag release builds all six native targets                           |
| Source-only workflow | Manual preview/publish on `main`; shared stable version tag, source archive, generated notes, and versioned Markdown changelog asset          |
| Runtime              | Fully local app process; no Docker/VPS runtime is part of the release                                                                    |

The desktop artifact contains AverQel Kinesis, its local static frontend, and
the backend process Electron starts and stops. No external application
repository is checked out or included in the desktop package. App-owned data
uses one default root, `~/.averqel-harness`; selected coding projects stay at
the paths chosen by the user.

Workflow artifact names use `AverQel-Kinesis-<platform>-<architecture>-<format>`.
For example, Linux x64 `.deb` and `.rpm` files are separate artifacts named
`AverQel-Kinesis-linux-x64-deb` and `AverQel-Kinesis-linux-x64-rpm`. A workflow
run uploads ten artifacts total: six Linux, two Windows, and two macOS.

## Signing requirements

Configure `WINDOWS_CSC_LINK`, `WINDOWS_CSC_KEY_PASSWORD`, `MACOS_CSC_LINK`,
`MACOS_CSC_KEY_PASSWORD`, `APPLE_ID`, `APPLE_APP_SPECIFIC_PASSWORD`, and
`APPLE_TEAM_ID` as GitHub Actions secrets before pushing a release tag or
attaching packages to an existing source release. The workflow fails before
building if any required release credential is missing.
Windows release installers are checked with Authenticode; macOS disk images
must pass Apple notarization and stapler validation. Manual artifacts are
unsigned and must be described as such.
