#!/usr/bin/env bash
set -Eeuo pipefail

repo_root="$(git rev-parse --show-toplevel)"
script="$repo_root/.github/scripts/next-semver.sh"
latest_tag_script="$repo_root/.github/scripts/latest-release-tag.sh"
temp_root="$(mktemp -d "${TMPDIR:-/tmp}/averqel-semver-test.XXXXXX")"
trap 'rm -rf -- "$temp_root"' EXIT

repo=""

new_repo() {
  local name="$1"
  repo="$temp_root/$name"
  mkdir -p "$repo"
  git -C "$repo" init --quiet
  git -C "$repo" config user.name "AverQel SemVer Test"
  git -C "$repo" config user.email "semver-test@example.invalid"
  printf 'baseline\n' > "$repo/fixture.txt"
  git -C "$repo" add fixture.txt
  GIT_AUTHOR_DATE="2026-10-29T17:00:00Z" \
    GIT_COMMITTER_DATE="2026-10-29T17:00:00Z" \
    git -C "$repo" commit --quiet -m "chore: test baseline"
  git -C "$repo" tag v1.0.0
  GIT_AUTHOR_DATE="2026-11-29T05:51:20Z" \
    GIT_COMMITTER_DATE="2026-11-29T05:51:20Z" \
    git -C "$repo" commit --quiet --allow-empty -m "chore: v1.0.1 release baseline"
  git -C "$repo" tag v1.0.1
  GIT_AUTHOR_DATE="2026-12-04T12:13:09Z" \
    GIT_COMMITTER_DATE="2026-12-04T12:13:09Z" \
    git -C "$repo" commit --quiet --allow-empty -m "chore: v1.0.2 source release baseline"
  git -C "$repo" tag v1.0.2
  git -C "$repo" tag archive/v0.3.0
}

add_commit() {
  local subject="$1"
  local body="${2:-}"
  printf '%s\n%s\n' "$subject" "$(git -C "$repo" rev-parse HEAD)" > "$repo/fixture.txt"
  git -C "$repo" add fixture.txt
  if [[ -n "$body" ]]; then
    git -C "$repo" commit --quiet -m "$subject" -m "$body"
  else
    git -C "$repo" commit --quiet -m "$subject"
  fi
}

expect_version() {
  local expected="$1"
  local actual
  actual="$(cd "$repo" && "$script" HEAD v1.0.2)"
  if [[ "$actual" != "$expected" ]]; then
    echo "Expected $expected, got $actual" >&2
    exit 1
  fi
}

expect_release_version() {
  local expected="$1"
  local base_tag="${2:-v1.0.2}"
  local actual
  actual="$(cd "$repo" && "$script" HEAD "$base_tag" v)"
  if [[ "$actual" != "$expected" ]]; then
    echo "Expected version tag $expected, got $actual" >&2
    exit 1
  fi
}

expect_auto_version() {
  local expected="$1"
  local actual
  actual="$(cd "$repo" && "$script" HEAD)"
  if [[ "$actual" != "$expected" ]]; then
    echo "Expected automatic version $expected, got $actual" >&2
    exit 1
  fi
}

new_repo fix
add_commit "fix(auth): handle expired sessions"
expect_version "v1.0.3"

new_repo feature
add_commit "feat(desktop): add workspace switcher"
expect_version "v1.0.3"

new_repo breaking_header
add_commit "feat(api)!: remove the legacy endpoint"
expect_version "v1.0.3"

new_repo breaking_footer
add_commit "fix(auth): rotate session credentials" $'Preserve compatibility details.\n\nBREAKING CHANGE: old session tokens are no longer accepted.'
expect_version "v1.0.3"

new_repo performance
add_commit "perf(search): reduce query latency"
expect_version "v1.0.3"

new_repo security
add_commit "security(auth): reject unsafe redirect targets"
expect_version "v1.0.3"

new_repo removal
add_commit "remove(api): retire the legacy endpoint"
expect_version "v1.0.3"

new_repo deprecation
add_commit "deprecate(api): mark the legacy endpoint for removal"
expect_version "v1.0.3"

new_repo revert
add_commit "revert: restore previous navigation behavior"
expect_version "v1.0.3"

new_repo no_release
add_commit "docs: clarify local setup"
if output="$(cd "$repo" && "$script" HEAD v1.0.2 2>&1)"; then
  echo "Expected docs-only history to require an explicit release version." >&2
  exit 1
fi
if [[ "$output" != *"No release-worthy Conventional Commit"* ]]; then
  echo "Expected a clear no-release message; got: $output" >&2
  exit 1
fi

new_repo initial_version
git -C "$repo" tag -d v1.0.0 v1.0.1 v1.0.2 >/dev/null
add_commit "feat: create the first versioned release"
expect_auto_version "v1.0.0"

new_repo next_version_after_release
add_commit "feat(query): add saved filters"
git -C "$repo" tag v1.0.3
add_commit "fix(search): handle empty queries"
expect_auto_version "v1.0.4"

new_repo unreachable_tag_is_ignored
base_branch="$(git -C "$repo" branch --show-current)"
git -C "$repo" checkout --quiet --orphan unrelated
git -C "$repo" rm -q -rf .
printf 'unrelated\n' > "$repo/unrelated.txt"
git -C "$repo" add unrelated.txt
git -C "$repo" commit --quiet -m "feat: unrelated history"
git -C "$repo" tag v9.99.0
git -C "$repo" checkout --quiet "$base_branch"
add_commit "fix(auth): handle expired sessions"
expect_auto_version "v1.0.3"

new_repo legacy_source_tag_does_not_reset_version
git -C "$repo" tag archive/v0.3.99
add_commit "fix(auth): handle expired sessions"
expect_auto_version "v1.0.3"

new_repo shared_release_tag_selection
latest_release_previous="$(cd "$repo" && bash "$latest_tag_script" source HEAD)"
if [[ "$latest_release_previous" != v1.0.2 ]]; then
  echo "Expected v1.0.2 as the latest release baseline, got $latest_release_previous" >&2
  exit 1
fi
GIT_AUTHOR_DATE="2026-12-05T15:00:00Z" \
  GIT_COMMITTER_DATE="2026-12-05T15:00:00Z" \
  add_commit "chore: move fixture timeline beyond v1.0.2"
git -C "$repo" tag v1.2.0
git -C "$repo" tag v2.0.0
source_previous="$(cd "$repo" && bash "$latest_tag_script" source HEAD)"
desktop_previous="$(cd "$repo" && bash "$latest_tag_script" desktop HEAD)"
before_current="$(cd "$repo" && bash "$latest_tag_script" desktop HEAD v2.0.0)"
if [[ "$source_previous" != v2.0.0 || "$desktop_previous" != v2.0.0 || "$before_current" != v1.2.0 ]]; then
  echo "Shared release tag selection failed: source=$source_previous desktop=$desktop_previous prior=$before_current" >&2
  exit 1
fi

echo "SemVer regression checks passed: archived v0.3 tag names are ignored and releases continue the 1.x sequence."
