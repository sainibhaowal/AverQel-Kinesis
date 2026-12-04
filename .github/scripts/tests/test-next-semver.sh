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
  git -C "$repo" commit --quiet -m "chore: test baseline"
  git -C "$repo" tag v0.3.0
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
  actual="$(cd "$repo" && "$script" HEAD v0.3.0)"
  if [[ "$actual" != "$expected" ]]; then
    echo "Expected $expected, got $actual" >&2
    exit 1
  fi
}

expect_release_version() {
  local expected="$1"
  local base_tag="${2:-v0.3.0}"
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
expect_version "v0.3.1"

new_repo initial_source_release
git -C "$repo" tag -d v0.3.0 >/dev/null
git -C "$repo" tag v1.0.0
expect_auto_version "v0.3.0"

new_repo feature
add_commit "feat(desktop): add workspace switcher"
expect_version "v0.3.1"

new_repo highest_level
add_commit "fix(api): handle missing records"
add_commit "feat(query): add saved filters"
add_commit "feat(desktop): add local workspace support"
expect_version "v0.3.1"

new_repo breaking_header
add_commit "feat(api)!: remove the legacy endpoint"
expect_version "v0.3.1"

new_repo breaking_footer
add_commit "fix(auth): rotate session credentials" $'Preserve compatibility details.\n\nBREAKING CHANGE: old session tokens are no longer accepted.'
expect_version "v0.3.1"

new_repo performance
add_commit "perf(search): reduce query latency"
expect_version "v0.3.1"

new_repo security
add_commit "security(auth): reject unsafe redirect targets"
expect_version "v0.3.1"

new_repo revert
add_commit "revert: restore previous navigation behavior"
expect_version "v0.3.1"

new_repo no_release
add_commit "docs: clarify local setup"
if output="$(cd "$repo" && "$script" HEAD v0.3.0 2>&1)"; then
  echo "Expected docs-only history to require an explicit release version." >&2
  exit 1
fi
if [[ "$output" != *"No release-worthy Conventional Commit"* ]]; then
  echo "Expected a clear no-release message; got: $output" >&2
  exit 1
fi

new_repo automatic_latest_tag
add_commit "feat(query): add saved filters"
expect_auto_version "v0.3.1"

new_repo release_fix
add_commit "fix(auth): handle expired sessions"
expect_release_version "v0.3.1"

new_repo release_tag_is_next_baseline
add_commit "feat(query): add saved filters"
git -C "$repo" tag v0.3.1
add_commit "fix(search): handle empty queries"
actual="$(cd "$repo" && "$script" HEAD)"
if [[ "$actual" != "v0.3.2" ]]; then
  echo "Expected latest v0.3 tag to be the baseline, got $actual" >&2
  exit 1
fi

new_repo unreachable_tag_is_ignored
base_branch="$(git -C "$repo" branch --show-current)"
git -C "$repo" checkout --quiet --orphan unrelated
git -C "$repo" rm -q -rf .
printf 'unrelated\n' > "$repo/unrelated.txt"
git -C "$repo" add unrelated.txt
git -C "$repo" commit --quiet -m "feat: unrelated history"
git -C "$repo" tag v0.99.0
git -C "$repo" checkout --quiet "$base_branch"
add_commit "fix(auth): handle expired sessions"
actual="$(cd "$repo" && "$script" HEAD)"
if [[ "$actual" != "v0.3.1" ]]; then
  echo "Expected unreachable release tags to be ignored, got $actual" >&2
  exit 1
fi

new_repo legacy_major_tag_is_ignored
git -C "$repo" tag v0.4.0
git -C "$repo" tag v1.0.0
add_commit "fix(auth): handle expired sessions"
expect_auto_version "v0.3.1"

new_repo release_channel_tags
git -C "$repo" tag v0.3.4
git -C "$repo" tag v1.2.0
git -C "$repo" tag v2.0.0
source_tag="$(cd "$repo" && bash "$latest_tag_script" source HEAD)"
desktop_tag="$(cd "$repo" && bash "$latest_tag_script" desktop HEAD)"
previous_desktop_tag="$(cd "$repo" && bash "$latest_tag_script" desktop HEAD v2.0.0)"
if [[ "$source_tag" != v0.3.4 || "$desktop_tag" != v2.0.0 || "$previous_desktop_tag" != v1.2.0 ]]; then
  echo "Release channel tag selection failed: source=$source_tag desktop=$desktop_tag previous=$previous_desktop_tag" >&2
  exit 1
fi
nonzero_source_tag="$(cd "$repo" && bash "$latest_tag_script" source HEAD)"
if [[ "$nonzero_source_tag" != v0.3.4 ]]; then
  echo "Source tag selection included a desktop or unrelated tag: $nonzero_source_tag" >&2
  exit 1
fi

echo "SemVer regression checks passed, including separate source and desktop tag selection."
