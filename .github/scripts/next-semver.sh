#!/usr/bin/env bash
set -euo pipefail

HEAD_SHA="${1:-HEAD}"
BASE_TAG="${2:-}"
TAG_PREFIX="${3:-v}"

[[ "$TAG_PREFIX" == "v" ]] || {
  echo "Invalid tag prefix '$TAG_PREFIX'; expected v" >&2
  exit 2
}

is_stable_tag() {
  [[ "$1" =~ ^v0\.3\.[0-9]+$ ]]
}

tag_version() {
  local version="$1"
  printf '%s' "${version#v}"
}

if [[ -n "$BASE_TAG" ]]; then
  is_stable_tag "$BASE_TAG" || {
    echo "Invalid base tag '$BASE_TAG'; expected v0.3.PATCH" >&2
    exit 2
  }
  git rev-parse --verify "$BASE_TAG^{commit}" >/dev/null || {
    echo "Base tag '$BASE_TAG' is not available locally" >&2
    exit 2
  }
  LAST_TAG="$BASE_TAG"
  BASE_VERSION="$(tag_version "$LAST_TAG")"
  COMMIT_RANGE="$LAST_TAG..$HEAD_SHA"
else
  mapfile -t STABLE_TAGS < <(
    while IFS= read -r tag; do
      if is_stable_tag "$tag"; then
        printf '%s\t%s\n' "$(tag_version "$tag")" "$tag"
      fi
    done < <(git tag --merged "$HEAD_SHA") \
      | sort -V -k1,1 -k2,2 \
      | cut -f2-
  )

  if ((${#STABLE_TAGS[@]} > 0)); then
    LAST_TAG="${STABLE_TAGS[${#STABLE_TAGS[@]}-1]}"
    BASE_VERSION="$(tag_version "$LAST_TAG")"
    COMMIT_RANGE="$LAST_TAG..$HEAD_SHA"
  else
    # The first source release establishes the requested v0.3.0 baseline.
    # Legacy desktop tags and commit history do not change this starting point.
    echo "${TAG_PREFIX}0.3.0"
    exit 0
  fi
fi

COMMIT_SUBJECTS="$(git log "$COMMIT_RANGE" --format='%s')"
COMMIT_BODIES="$(git log "$COMMIT_RANGE" --format='%b')"
if ! grep -Eq '^[[:alnum:]_-]+(\([^)]*\))?!:[[:space:]]|^(feat|fix|perf|revert|security)(\([^)]*\))?:[[:space:]]' <<< "$COMMIT_SUBJECTS" \
  && ! grep -Eq '^[[:space:]]*BREAKING[ -]CHANGE:' <<< "$COMMIT_BODIES"; then
  echo "No release-worthy Conventional Commit found since ${LAST_TAG:-the start of history}. Use feat:, fix:, perf:, revert:, security:, or a BREAKING CHANGE marker." >&2
  exit 3
fi

IFS=. read -r _ _ PATCH <<< "$BASE_VERSION"
PATCH=$((PATCH + 1))
echo "${TAG_PREFIX}0.3.${PATCH}"
