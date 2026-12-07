# Changelog

This folder records user-facing changes to AverQel Kinesis. On each pull
request, automation generates `entries/pr-<number>.md` from its title,
description, commit subjects, labels, and affected product areas. The record is
committed to the pull request branch and reaches `main` with the code when that
pull request merges.

Browse the [automatic per-PR change records](entries/).

The source semantic release gathers the matching PR records into its GitHub
release notes and versioned Markdown download. It also opens a protected-branch
pull request that adds `vX.Y.Z.md` here and updates this index. Merge that
generated PR for the versioned changelog to appear on `main`.

Source-only and desktop releases share one version sequence. The canonical
local release tags now run `v1.0.0 → v1.0.1 → v1.0.2`. The old `v0.3.0` name
is retained as the local archive ref `archive/v0.3.0`.

## Unreleased

### Added and improved

- Added CPU ONNX runtime support for local embedding and reranking models,
  including discovery of downloaded model files in their ONNX subdirectories.
- Updated document ingestion and Query retrieval to honor the selected
  embedding and reranking providers. Semantic ranking now checks embedding
  provider, model, and vector dimensions; hybrid retrieval can retain BM25
  evidence when semantic inference is unavailable or incompatible.
- Updated local OCR to use the configured RapidOCR ONNX runtime and language
  settings.
- Improved local model setup and provider guidance, including clearer download
  progress and completion feedback.
- Adjusted desktop backend packaging and startup handling for the local
  runtime.
- Added categorized release-note generation and version-specific changelog
  output for future source and desktop releases, with both release types
  continuing from the highest existing stable tag with a nonzero major.
- Separated version-number calculation from release-note comparison: the next
  version follows the highest semantic version, while notes compare from the
  chronologically latest tag. Future source tags are annotated with a tagger
  and UTC timestamp.
- Added Audio, EPUB, and MBOX document ingestion alongside built-in connectors
  (Git, Confluence, Obsidian, Paperless, YouTube) and local SQLite/Edge vector
  indexing with evidence planning.
- Added Global Quick-Switcher (`Cmd+K`), rich Query/MCP widget cards, extended
  chart visuals, and interactive 3D/2D memory and document Knowledge Graph views.
- Added DeepSpace Turn-by-Turn Snapshots & Time-Machine Revert, Write-Ahead
  Crash Recovery & Resume, Cross-Workspace Session Handoff, Inline Diff Review
  Comments with Composer Chips, and the full-screen Interactive Terminal TUI.
- Added cross-platform DeepSpace Agent Desktop OS Tools (`desktop_screenshot`,
  `desktop_read_clipboard`, `desktop_write_clipboard`, `desktop_open_app`,
  `desktop_open_url`, `desktop_list_windows`) and a categorized Native Tools
  Catalogue UI in DeepSpace Settings.
- Added Electron Auto-Updater (`electron-updater`), `averqel://` deep-link
  protocol routing, and native OS toast notifications for DeepSpace run
  completion and approval prompts.

## Commits since v1.0.2 (5 commits)

| Date | Commit | Subject |
| --- | --- | --- |
| 2026-12-04 | [`9852d06e`](https://github.com/sainibhaowal/AverQel-Kinesis/commit/9852d06e1ee53e1f76267b750f452f32cbfa48c2) | fix desktop release workflow failures |
| 2026-12-04 | [`567e4e39`](https://github.com/sainibhaowal/AverQel-Kinesis/commit/567e4e39379d23fb4fb1fabdb8ba49de50e70483) | Merge pull request #14 from sainibhaowal/fix/desktop-release-ci |
| 2026-12-04 | [`55b4e964`](https://github.com/sainibhaowal/AverQel-Kinesis/commit/55b4e96452ad8397a02de6910e514428e8dc8911) | docs: organize changelog by release version |
| 2026-12-04 | [`6816b248`](https://github.com/sainibhaowal/AverQel-Kinesis/commit/6816b248e51449c39ff02975337e0b1013e89204) | docs: expand v0.3.0 release notes |
| 2026-12-04 | [`d12075a5`](https://github.com/sainibhaowal/AverQel-Kinesis/commit/d12075a5d8e90ee1faf73eba50b76841e983bea5) | feat(release): generate categorized versioned release notes |

## Published versions

This historical index currently records versions through `v1.0.2`. Future
source release versions and their notes are listed on the
[GitHub Releases page](https://github.com/sainibhaowal/AverQel-Kinesis/releases).

| Version | Release | Tagger date | Summary |
| --- | --- | --- | --- |
| [v1.0.2](v1.0.2.md) | Source only | 2026-12-05 | Grounded Query and DeepSpace workflow expansion, MCP/provider improvements, and source release. |
| [v1.0.1](v1.0.1.md) | Desktop | 2026-11-29 | Desktop release updates for DeepSpace, local runtime packaging, and release validation. |
| [v1.0.0](v1.0.0.md) | Workstation | 2026-10-29 | Initial tagged AverQel Kinesis autonomous agent workstation release. |

## Archived version alias

The former `v0.3.0` local tag is preserved as [`archive/v0.3.0`](v0.3.0.md)
and points to the same commit as `v1.0.2`. The next version is `v1.0.3`.

The hosted release still has the old `v0.3.0` name; remote Git access was
unavailable, so its ref and release assets were not changed.
