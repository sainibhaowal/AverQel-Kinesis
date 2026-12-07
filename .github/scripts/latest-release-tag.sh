#!/usr/bin/env bash
set -euo pipefail

if (($# < 2 || $# > 3)); then
  echo "Usage: $0 <source|desktop> <commit-ish> [tag-to-exclude]" >&2
  exit 2
fi

channel="$1"
commit="$2"
exclude_tag="${3:-}"
git rev-parse --verify "$commit^{commit}" >/dev/null

case "$channel" in
  # Both release types share the canonical nonzero-major version sequence.
  # Archived legacy refs such as archive/v0.3.0 do not match this pattern.
  source|desktop) pattern='^v[1-9][0-9]*\.(0|[1-9][0-9]*)\.(0|[1-9][0-9]*)$' ;;
  *) echo "Unknown release channel: $channel" >&2; exit 2 ;;
esac

matches="$(while IFS= read -r tag; do
  [[ "$tag" =~ $pattern ]] || continue
  [[ "$tag" == "$exclude_tag" ]] && continue
  timestamp="$(git for-each-ref --format='%(creatordate:unix)' "refs/tags/$tag")"
  [[ "$timestamp" =~ ^[0-9]+$ ]] || continue
  printf '%s\t%s\n' "$timestamp" "$tag"
done < <(git tag --merged "$commit"))"

if [[ -n "$matches" ]]; then
  sort -n -k1,1 -k2,2V <<< "$matches" | tail -n 1 | cut -f 2-
fi
