# Release security and artifact boundaries

The desktop build workflow uses native runners for Linux, Windows, and macOS
targets. Manual runs upload selected workflow artifacts only. A stable version
tag builds every supported target and publishes a GitHub Release only after
package verification, release-asset checks, and required code-signing steps.
It never starts a VPS deployment.

The tag-triggered workflow validates the stable tag format, requires the tag
commit to be reachable from `main`, checks signing credentials, and verifies
the build and release assets. Repository rules should still restrict creation
of release tags to authorized maintainers.

Pull requests use `.github/workflows/ci.yml` instead. The required `CI Passed`
check covers source quality, dependency audits, backend and frontend tests,
loopback browser E2E, Electron shell tests, and a Linux packaged-backend smoke
test, and reusable Windows native-runtime checks. It does not imply that every
native installer has been built; the release tag pipeline performs that full
six-target check.

## Source-only semantic releases

After a pull request is merged to `main`, run **Actions → Source semantic
release** with the `main` branch selected. If no reachable `v0.3.x` tag exists,
`preview` proposes the initial `v0.3.0` baseline. After that tag exists, preview
uses release-worthy Conventional Commits since the latest reachable `v0.3.x`
tag and proposes the next patch version. `feat:`, `fix:`, `perf:`, `revert:`,
`security:`, and breaking changes all increment the patch while keeping the source series on
`v0.3.x`; docs-only and maintenance-only changes produce no release. `publish`
creates the source-only GitHub Release and its `v0.3.x` tag. The release
preview renders categorized notes for its selected `main` commit. A later
publish run calculates and renders the notes again for the `main` commit
selected by that run, so review the publish run's summary before treating its
notes as final.

Each source release includes the generated category-based notes, GitHub source
ZIP and tarball, and a downloadable `CHANGELOG-vX.Y.Z.md` asset. After
publishing, the workflow opens a pull request with that version file and the
updated changelog index. It does not write directly to protected `main`; the
generated pull request receives the required CI run and still needs review.
Source releases contain no desktop installers. The `v0.*` tags are excluded
from the desktop workflow and source releases are not marked as latest, which
preserves the latest desktop download link.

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

Categories include Breaking Changes, optional Highlights, New Features,
Improvements, Bug Fixes, Security, Performance, Documentation, Dependencies,
Build and Release, Maintenance, and Other Changes. Maintainers can apply
`release:highlight` to a notable PR. Apply `skip-changelog` to internal-only
changes. The generator preserves GitHub's PR links, contributor credits, and
full comparison link so every entry can be checked against the merged work.

The generated changelog update is a normal PR. Repository Actions settings
must allow workflows to create pull requests. The release workflow dispatches
`CI` for the generated branch; required branch protection and human review
remain in force.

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
| Signing              | Manual artifacts are unsigned; tag releases require Windows signing and macOS signing/notarization secrets                               |
| Build workflow       | Manual native-architecture artifact builds or complete six-target tag releases                                                           |
| Source-only workflow | Manual preview/publish on `main`; `v0.*` source archive, generated notes, and versioned Markdown changelog asset                           |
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
`APPLE_TEAM_ID` as GitHub Actions secrets before pushing a release tag. The
workflow fails before building if any required release credential is missing.
Windows release installers are checked with Authenticode; macOS disk images
must pass Apple notarization and stapler validation. Manual artifacts are
unsigned and must be described as such.
