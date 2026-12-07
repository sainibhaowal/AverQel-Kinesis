## Summary

<!-- Optional: a short user-facing summary adds context to the generated release notes. -->

## Automatic changelog

Use a concise Conventional Commit PR title (for example,
`feat(workspaces): add project folder search`). Maintainers can apply
`release:highlight` to call out a release highlight.

No manual changelog edit is required. Before merge, automation writes or updates
`CHANGELOGS/entries/pr-<number>.md` on this PR branch using its title, Summary,
commit subjects, category, and affected product areas. The updated commit gets
a fresh full CI run. Merging this PR saves the generated changelog record to
`main` with the code.

## Scope

- [ ] Backend
- [ ] Frontend
- [ ] Desktop
- [ ] CI/CD or deployment
- [ ] Documentation only

## Verification

List the commands run locally and the important results.

## Safety checklist

- [ ] No secrets, private keys, `.env` files, model files, or generated caches are included.
- [ ] Tenant isolation, authentication, and authorization remain enforced.
- [ ] Migrations and rollback impact are documented, if applicable.
- [ ] Documentation impact is addressed; the changelog record is generated automatically.
- [ ] I reviewed the complete diff and unrelated files are not included.
- [ ] I have the right to submit this contribution under the Apache-2.0 license.
