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
  source) pattern='^v0\.3\.[0-9]+$' ;;
  desktop) pattern='^v[1-9][0-9]*\.[0-9]+\.[0-9]+$' ;;
  *) echo "Unknown release channel: $channel" >&2; exit 2 ;;
esac

matches="$(git tag --merged "$commit" | grep -E "$pattern" | sort -V || true)"
if [[ -n "$exclude_tag" ]]; then
  matches="$(grep -Fvx "$exclude_tag" <<< "$matches" || true)"
fi
if [[ -n "$matches" ]]; then
  tail -n 1 <<< "$matches"
fi
