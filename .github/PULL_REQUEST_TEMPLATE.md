## Problem and approach

<!-- Explain the problem, the user or operator impact, and the resulting behavior. -->

## Change classification

- [ ] Feature
- [ ] Bug fix
- [ ] Breaking change
- [ ] Security or privacy
- [ ] Dependency or build
- [ ] CI, release, or repository policy
- [ ] Documentation only

## Affected product areas

- [ ] Backend API or local runtime
- [ ] Database, migrations, or persistent data
- [ ] Authentication, authorization, tenant isolation, or secrets
- [ ] Frontend or browser workflows
- [ ] Electron shell or desktop runtime
- [ ] Desktop packaging: Linux / Windows (list architectures and formats below)
- [ ] Developer, operator, or release documentation

**Interfaces, routes, schemas, settings, events, or artifacts affected:**

<!-- Include API compatibility, config changes, and exact package targets as applicable. -->

## Implementation and compatibility

<!-- Summarize the approach, important edge/failure cases, compatibility, and rollout or recovery needs. -->

## Data and operational impact

- **Migration or existing-data impact:** None / Describe
- **External service or credential impact:** None / Describe
- **Operational steps, monitoring, rollback, or recovery:** None / Describe

<!-- For migrations or destructive/data-retention changes, describe upgrade, downgrade/recovery, and data-preservation behavior. -->

## Security and privacy review

- **Identity, permissions, and tenant boundaries:** None affected / Describe
- **Secrets, personal data, logs, and artifacts:** None affected / Describe
- **Threat or abuse cases considered:** None affected / Describe

<!-- Explain any changed security boundary. Do not include secret values or personal data. -->

## Verification evidence

| Check | Command or CI job | Result / link |
| --- | --- | --- |
| Focused behavior tests |  |  |
| Static, type, or security checks |  |  |
| Integration, migration, or browser tests (if applicable) |  |  |
| Desktop build or package checks (if applicable) |  |  |

**Not run or skipped, with reason:**

<!-- State exact environmental limits. Never describe a partial run as the full suite. -->

## Release Notes

<!-- Use the same headings and order as CHANGELOGS/vX.Y.Z.md. Write concise, user-facing details under applicable headings. Replace "None / Describe" with "None" if the topic was reviewed and does not apply; otherwise describe the change. The generator omits empty topics. In Testing and Verification, report only checks that were actually run and their outcomes. -->

### Release Summary
None / Describe

### Release Impact
None / Describe

### Highlights
None / Describe

### New Features
None / Describe

### Improvements
None / Describe

### Bug Fixes
None / Describe

### Security Changes
None / Describe

### Performance Changes
None / Describe

### Breaking Changes
None / Describe

### Migrations and Compatibility
None / Describe

### Upgrade Notes
None / Describe

### Platform and Package Changes
None / Describe

### Documentation Changes
None / Describe

### Operational Impact
None / Describe

### Dependencies
None / Describe

### Maintenance
None / Describe

### Testing and Verification
None / Describe

### Known Limitations
None / Describe

### Other Changes
None / Describe

## Completion checklist

- [ ] I reviewed the full diff and kept unrelated changes out of this PR.
- [ ] Tests cover the changed behavior and relevant boundary/failure cases.
- [ ] Tests used isolated/disposable resources; no active development, staging, or production service was targeted.
- [ ] Documentation impact is addressed, including DeepSpace chapter and TOC when applicable.
- [ ] No secrets, private keys, `.env` files, user data, generated caches, or unintended build artifacts are included.
- [ ] Existing authentication, authorization, tenant isolation, encryption, and API compatibility are preserved or explicitly covered above.
- [ ] Desktop changes keep Kinesis local and standalone; no NeoSIS runtime or server deployment is introduced.
- [ ] Dependency/license and third-party notice impact is reviewed when dependencies or redistributed assets changed.
- [ ] I have the right to submit this contribution under the Apache-2.0 license.
