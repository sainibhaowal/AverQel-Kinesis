# Security policy

AverQel treats authentication, tenant isolation, document access, connector
credentials, and release integrity as security boundaries.

## Supported releases

| Version line                     | Security support                              |
| -------------------------------- | --------------------------------------------- |
| Protected `main`                 | Active fixes and coordinated security updates |
| Latest published AverQel release | Active fixes and security updates             |
| Older releases                   | Upgrade first; no backports are promised      |

Security support applies to the published desktop app and the documented
source build. Modified source or unsupported third-party integrations may
change the impact or remediation path.

## Report a vulnerability privately

Please use the repository's [private security advisory form](https://github.com/sainibhaowal/AverQel-Kinesis/security/advisories/new).
Do not create a public issue, commit, pull request, or chat message containing
exploitable details. If the advisory form is unavailable, contact the project
maintainers privately through GitHub before sharing technical details.

Include:

- affected version or commit;
- a concise impact description;
- reproducible steps or a minimal proof of concept;
- affected endpoints, roles, tenants, or deployment conditions;
- a suggested mitigation, if known.

Please redact credentials, personal data, customer documents, OAuth tokens,
SSH keys, and production host details. We will acknowledge a useful report,
verify the impact, coordinate a fix, and publish release notes when disclosure
is safe. Please allow reasonable time for triage and remediation before public
disclosure; coordinated disclosure dates are agreed with the reporter.

## Scope

Please report issues involving authentication, authorization, tenant
isolation, document access, file or prompt processing, SSRF, OAuth and MCP
connectors, secret handling, release integrity, or a vulnerability that is
reachable through a documented AverQel deployment.

Reports about an upstream dependency are still useful when AverQel exposes the
affected path. We may coordinate the fix with that upstream project.

When testing in good faith, avoid accessing data that is not yours, deleting
or modifying data, degrading availability, persistence, or social engineering.
Stop testing and report immediately if you encounter real user data.

## Operational security controls

- Build secrets belong in GitHub Actions secrets, not source control. Runtime
  provider secrets belong in the app's encrypted local storage.
- Release Please creates the release tag and published GitHub release when
  its generated release pull request is merged. The Desktop packages
  workflow is then run manually: it builds from the latest release tag,
  smoke-tests every installer, verifies all release files (including
  `SHA256SUMS`) before attaching them to that release, and overwrites them
  on re-runs. Windows installers are unsigned; no code-signing credentials
  are required or stored.
- Desktop assets are checksummed and verified before they are attached to
  the published release.
- OAuth tokens are encrypted, user-scoped, and excluded from browser and log
  payloads.

See [`.github/RELEASE_SECURITY.md`](.github/RELEASE_SECURITY.md) for release
workflow permissions, artifact checks, and publication controls.
