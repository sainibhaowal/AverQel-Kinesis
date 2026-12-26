# Changelog

## [1.1.2](https://github.com/sainibhaowal/AverQel-Kinesis/compare/v1.1.1...v1.1.2) (2026-12-26)


### Bug Fixes

* **backend:** restore terminals facade re-exports for ManagedProcess and _WindowsPtyHost ([81e436a](https://github.com/sainibhaowal/AverQel-Kinesis/commit/81e436a45920734d1c18c933a00207bffb037099))
* **backend:** update moved imports in run_backend.py for packaged startup ([111f071](https://github.com/sainibhaowal/AverQel-Kinesis/commit/111f0712d805d60b264cb49e2eaf847930a53f6b))
* **backend:** upgrade pypdf to 7.2.0 and fix facade import order ([485ef0a](https://github.com/sainibhaowal/AverQel-Kinesis/commit/485ef0a391af659173d1ce1a8e6d33ae3b3c7c38))
* **frontend:** resolve prod pnpm audit advisories and use next/link in privacy docs ([485fd5f](https://github.com/sainibhaowal/AverQel-Kinesis/commit/485fd5fffc350d34d1cba0cb72754f5a6557f77f))

## [1.1.1](https://github.com/sainibhaowal/AverQel-Kinesis/compare/v1.1.0...v1.1.1) (2026-12-17)


### Bug Fixes

* **ci:** skip full CI jobs on Release Please PRs and release merge ([6df7b2c](https://github.com/sainibhaowal/AverQel-Kinesis/commit/6df7b2c8bfbd12f1eacd4571497a2e9b28ca5883))

## [1.1.0](https://github.com/sainibhaowal/AverQel-Kinesis/compare/v1.0.2...v1.1.0) (2026-12-14)


### Features

* **backend:** add DeepSpace Desktop OS tools, TUI, snapshots, crash recovery, ingestion, and docs ([582189a](https://github.com/sainibhaowal/AverQel-Kinesis/commit/582189aa5a49139da31677a84004b3193445cbc4))
* **deepspace,desktop:** add Desktop OS tools, Deep Links, Auto-Updater, and release changelog automation ([89808ea](https://github.com/sainibhaowal/AverQel-Kinesis/commit/89808ea1817408137e52bd7c8907aa4d373273ea))
* **deepspace:** add mini pairing and ephemeral btw ([f92b09f](https://github.com/sainibhaowal/AverQel-Kinesis/commit/f92b09f75425599fbf35164f525dd6c7126c7dab))
* **deepspace:** add mini pairing and ephemeral btw ([fefe240](https://github.com/sainibhaowal/AverQel-Kinesis/commit/fefe2407929488371e86cca14b8d1f2340f87248))
* **deepspace:** document Desktop OS tools in agent policy and inspect capability ([d15e98c](https://github.com/sainibhaowal/AverQel-Kinesis/commit/d15e98c22f99de623aacb32d9f912004e55dfcbb))
* **desktop:** add Auto-Updater, averqel:// Deep Links, OS Notifications, and Desktop OS Tools ([363ff15](https://github.com/sainibhaowal/AverQel-Kinesis/commit/363ff1514700e43775381978a0aff93161f00f80))
* **frontend:** add DeepSpace desktop shell bridge, categorized tools UI, charts, knowledge graph, and review/revert UX ([76c9596](https://github.com/sainibhaowal/AverQel-Kinesis/commit/76c9596689c01d1620aee2054f133267062f6283))
* **release:** generate categorized versioned release notes ([d12075a](https://github.com/sainibhaowal/AverQel-Kinesis/commit/d12075a5d8e90ee1faf73eba50b76841e983bea5))


### Bug Fixes

* **changelog,frontend:** backfill PR [#1](https://github.com/sainibhaowal/AverQel-Kinesis/issues/1)-[#15](https://github.com/sainibhaowal/AverQel-Kinesis/issues/15) changelog entries and override unzipper to 0.12.5 ([305d848](https://github.com/sainibhaowal/AverQel-Kinesis/commit/305d848c8798556212b54da5ea573eb76adb99f7))
* **ci,desktop:** sync desktop pnpm-lock.yaml and allow PR changelog bootstrap when base lacks workflow ([7b23319](https://github.com/sainibhaowal/AverQel-Kinesis/commit/7b23319cf3c920b1d9d65560999816a4669f3eac))
* **ci:** group GITHUB_OUTPUT redirects in source-release workflow for shellcheck SC2129 ([2f16fdf](https://github.com/sainibhaowal/AverQel-Kinesis/commit/2f16fdf4e5ac1560a49dc88ab5888b9bdb00b8a7))
* **ci:** restore dependency-review capability guard and fix office runtime job ([826240a](https://github.com/sainibhaowal/AverQel-Kinesis/commit/826240aaa0b45e3cfc00310679586c270f817b47))
* **ci:** switch pr-release-labels workflow from pull_request_target t… ([ec65d63](https://github.com/sainibhaowal/AverQel-Kinesis/commit/ec65d63233f367e505ea022f673c79f1d5adaec6))
* **ci:** switch pr-release-labels workflow from pull_request_target to pull_request ([ac1b15c](https://github.com/sainibhaowal/AverQel-Kinesis/commit/ac1b15c863ed18cea6f52f285ba93dd86dbfc701))
* **deepspace:** declare user_message slot on _TurnState and update plugin/inspect test expectations ([0e5d852](https://github.com/sainibhaowal/AverQel-Kinesis/commit/0e5d852dc08b2dffbb419e28251929f16f80bb2c))
* **desktop:** update packaged backend smoke routes to current provider and plugin endpoints ([7d6c340](https://github.com/sainibhaowal/AverQel-Kinesis/commit/7d6c34059adf35157747f7b5e5ec15a7c31a1e2a))
* **frontend:** override unzipper to 0.12.5 for GHSA-2756-j7rr-9464 ([382e6f2](https://github.com/sainibhaowal/AverQel-Kinesis/commit/382e6f29de66953fac370eecf466fbb7d2b99c3a))
* **release:** parse changelog table after preamble ([a93b0b4](https://github.com/sainibhaowal/AverQel-Kinesis/commit/a93b0b4ebb9318ca027f33c47f8838906e025b69))
* **release:** parse changelog table after preamble ([9cd26f5](https://github.com/sainibhaowal/AverQel-Kinesis/commit/9cd26f5c28f580b608fd3e71e5c5130c5bd7ce44))
* **release:** push canonical tags with actions token ([60ff653](https://github.com/sainibhaowal/AverQel-Kinesis/commit/60ff6533017dbd53f9f5fe8ed16844f3e1f2a548))
* **release:** push canonical tags with actions token ([0845e2a](https://github.com/sainibhaowal/AverQel-Kinesis/commit/0845e2aa8d7cf823ca40ffae6dd4f4fcddc58c0a))
* **release:** safely backfill historical tag refs ([a52d516](https://github.com/sainibhaowal/AverQel-Kinesis/commit/a52d516a939dbe5d2c74f8738eb2f4352029ff7d))
* **release:** safely backfill historical tag refs ([79018b8](https://github.com/sainibhaowal/AverQel-Kinesis/commit/79018b8be8fa322a206b8635e945f6114916189f))
* **release:** safely restore canonical historical tags ([9473995](https://github.com/sainibhaowal/AverQel-Kinesis/commit/94739954a3085e040c69b8c5f694590abebef927))
* **release:** safely restore canonical historical tags ([04bec0c](https://github.com/sainibhaowal/AverQel-Kinesis/commit/04bec0c723486b32adc759ae079702fecc3ad43f))

## [1.0.2](https://github.com/sainibhaowal/AverQel-Kinesis/releases/tag/v1.0.2) (2026-12-04)

See [v1.0.2.md](v1.0.2.md) for the full historical record. Releases from the next version onward are generated here by Release Please from Conventional Commit titles.
