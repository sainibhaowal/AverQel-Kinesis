#!/usr/bin/env bash
set -Eeuo pipefail

repo_root="$(git rev-parse --show-toplevel)"
script="$repo_root/.github/scripts/next-semver.sh"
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
  git -C "$repo" commit --quiet -m "chore: test baseline"
  git -C "$repo" tag v1.2.13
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
  actual="$(cd "$repo" && "$script" HEAD v1.2.13)"
  if [[ "$actual" != "$expected" ]]; then
    echo "Expected $expected, got $actual" >&2
    exit 1
  fi
}

expect_source_version() {
  local expected="$1"
  local base_tag="${2:-v1.2.13}"
  local actual
  actual="$(cd "$repo" && "$script" HEAD "$base_tag" source-v)"
  if [[ "$actual" != "$expected" ]]; then
    echo "Expected source tag $expected, got $actual" >&2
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
expect_version "v1.2.14"

new_repo feature
add_commit "feat(desktop): add workspace switcher"
expect_version "v1.3.0"

new_repo highest_level
add_commit "fix(api): handle missing records"
add_commit "feat(query): add saved filters"
add_commit "feat(desktop): add local workspace support"
expect_version "v1.3.0"

new_repo breaking_header
add_commit "feat(api)!: remove the legacy endpoint"
expect_version "v2.0.0"

new_repo breaking_footer
add_commit "fix(auth): rotate session credentials" $'Preserve compatibility details.\n\nBREAKING CHANGE: old session tokens are no longer accepted.'
expect_version "v2.0.0"

new_repo performance
add_commit "perf(search): reduce query latency"
expect_version "v1.2.14"

new_repo revert
add_commit "revert: restore previous navigation behavior"
expect_version "v1.2.14"

new_repo no_release
add_commit "docs: clarify local setup"
if output="$(cd "$repo" && "$script" HEAD v1.2.13 2>&1)"; then
  echo "Expected docs-only history to require an explicit release version." >&2
  exit 1
fi
if [[ "$output" != *"No release-worthy Conventional Commit"* ]]; then
  echo "Expected a clear no-release message; got: $output" >&2
  exit 1
fi

new_repo automatic_latest_tag
add_commit "feat(query): add saved filters"
expect_auto_version "v1.3.0"

new_repo source_release_prefix
add_commit "fix(auth): handle expired sessions"
expect_source_version "source-v1.2.14"

new_repo source_tag_is_next_baseline
add_commit "feat(query): add saved filters"
git -C "$repo" tag source-v1.3.0
add_commit "fix(search): handle empty queries"
actual="$(cd "$repo" && "$script" HEAD)"
if [[ "$actual" != "v1.3.1" ]]; then
  echo "Expected mixed-tag history to use source-v1.3.0 as baseline, got $actual" >&2
  exit 1
fi

new_repo unreachable_tag_is_ignored
base_branch="$(git -C "$repo" branch --show-current)"
git -C "$repo" checkout --quiet --orphan unrelated
git -C "$repo" rm -q -rf .
printf 'unrelated\n' > "$repo/unrelated.txt"
git -C "$repo" add unrelated.txt
git -C "$repo" commit --quiet -m "feat: unrelated history"
git -C "$repo" tag source-v99.0.0
git -C "$repo" checkout --quiet "$base_branch"
add_commit "fix(auth): handle expired sessions"
actual="$(cd "$repo" && "$script" HEAD)"
if [[ "$actual" != "v1.2.14" ]]; then
  echo "Expected unreachable release tags to be ignored, got $actual" >&2
  exit 1
fi

echo "SemVer regression checks passed (12 cases)."
