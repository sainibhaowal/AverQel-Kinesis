#!/usr/bin/env bash
set -euo pipefail

HEAD_SHA="${1:-HEAD}"
BASE_TAG="${2:-}"
TAG_PREFIX="${3:-v}"
SCRIPT_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"

[[ "$TAG_PREFIX" == "v" ]] || {
  echo "Invalid tag prefix '$TAG_PREFIX'; expected v" >&2
  exit 2
}

is_stable_tag() {
  [[ "$1" =~ ^v[1-9][0-9]*\.(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)$ ]]
}

tag_version() {
  local version="$1"
  printf '%s' "${version#v}"
}

if [[ -n "$BASE_TAG" ]]; then
  is_stable_tag "$BASE_TAG" || {
    echo "Invalid base tag '$BASE_TAG'; expected a nonzero-major vMAJOR.MINOR.PATCH tag" >&2
    exit 2
  }
  git rev-parse --verify "$BASE_TAG^{commit}" >/dev/null || {
    echo "Base tag '$BASE_TAG' is not available locally" >&2
    exit 2
  }
  VERSION_TAG="$BASE_TAG"
  BASE_VERSION="$(tag_version "$VERSION_TAG")"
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
    VERSION_TAG="${STABLE_TAGS[${#STABLE_TAGS[@]}-1]}"
    BASE_VERSION="$(tag_version "$VERSION_TAG")"
  else
    # Archived legacy refs do not define the canonical release sequence.
    # The first canonical application release starts at v1.0.0.
    echo "${TAG_PREFIX}1.0.0"
    exit 0
  fi
fi

PREVIOUS_TAG="$(bash "$SCRIPT_DIR/latest-release-tag.sh" source "$HEAD_SHA")"
if [[ -n "$PREVIOUS_TAG" ]]; then
  COMMIT_RANGE="$PREVIOUS_TAG..$HEAD_SHA"
else
  COMMIT_RANGE="$HEAD_SHA"
fi

COMMIT_SUBJECTS="$(git log "$COMMIT_RANGE" --format='%s')"
COMMIT_BODIES="$(git log "$COMMIT_RANGE" --format='%b')"
if ! grep -Eq '^[[:alnum:]_-]+(\([^)]*\))?!:[[:space:]]|^(feat|fix|perf|revert|security|remove|deprecate)(\([^)]*\))?:[[:space:]]' <<< "$COMMIT_SUBJECTS" \
  && ! grep -Eq '^[[:space:]]*BREAKING[ -]CHANGE:' <<< "$COMMIT_BODIES"; then
  echo "No release-worthy Conventional Commit found since ${PREVIOUS_TAG:-the start of history}. Use feat:, fix:, perf:, revert:, security:, remove:, deprecate:, or a BREAKING CHANGE marker." >&2
  exit 3
fi

IFS=. read -r _ _ PATCH <<< "$BASE_VERSION"
PATCH=$((PATCH + 1))
echo "${TAG_PREFIX}${BASE_VERSION%.*}.${PATCH}"
