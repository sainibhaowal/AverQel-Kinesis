# Support

For account or product questions, use **Support Centre** in the signed-in
AverQel workspace when it is available. Tickets support a private reply thread,
status tracking, and validated attachments. Response targets are operational
targets, not a guaranteed response time. Self-hosted operators can also use
the project issue tracker for reproducible bugs and deployment problems.

## Start here

1. Check the [in-app product documentation](https://averqel.com/documentation) and relevant
   release notes. Repository contributors can also browse the
   [DeepSpace manual](backend/docs/deepspace/README.md) and
   [backend testing and isolation guidance](backend/docs/platform/03-testing.md).
2. Check the [changelog](CHANGELOGS/CHANGELOG.md) for known behavior changes.
3. For a desktop issue, capture the app version, operating system, provider,
   first failing message, and redacted logs from the AverQel home directory.
4. For a reproducible open-source bug, search the
   [issue tracker](https://github.com/sainibhaowal/AverQel-Kinesis/issues), then
   [open an issue](https://github.com/sainibhaowal/AverQel-Kinesis/issues/new) with
   steps, expected behavior, actual behavior, environment, and redacted
   diagnostics. Do not post private account or customer details there.

## What to include

- AverQel Kinesis release or commit and whether the issue is local, desktop, or VPS;
- operating system, browser or Electron version, and relevant provider;
- the smallest reproducible steps and the first failing log message;
- whether the issue affects one tenant/user or all tenants/users;
- what changed immediately before the failure.

Feature requests should explain the user problem, proposed behavior, and any
security or tenant-isolation implications. Do not use public issues for
production incidents containing sensitive data; contact the maintainers
privately instead.

## Contact

Use the in-app Support Centre for account-specific conversations. Use the
[issue tracker](https://github.com/sainibhaowal/AverQel-Kinesis/issues) for public,
reproducible open-source issues. For other private details, contact
`support@averqel.com`. Suspected vulnerabilities must use the private process
in [`SECURITY.md`](SECURITY.md), not ordinary support.

## Do not post publicly

Never include passwords, API keys, OAuth codes, access tokens, SSH private
keys, `.env` contents, customer documents, or unredacted production logs.
Security vulnerabilities belong in a private GitHub Security Advisory; see
[`SECURITY.md`](SECURITY.md).

## Useful diagnostics

```bash
git status --short
ls -la ~/.averqel-harness/logs
```

Always redact hostnames, credentials, tokens, personal data, and document
content before sharing output.

For a suspected vulnerability, stop public discussion and follow
[`SECURITY.md`](SECURITY.md). For conduct concerns, follow
[`CODE_OF_CONDUCT.md`](CODE_OF_CONDUCT.md).
