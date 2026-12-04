#!/usr/bin/env bash
set -euo pipefail

: "${GITHUB_REPOSITORY:?GITHUB_REPOSITORY is required}"
: "${GH_TOKEN:?GH_TOKEN is required}"

label_endpoint="repos/${GITHUB_REPOSITORY}/labels/skip-changelog"
if gh api "$label_endpoint" >/dev/null 2>&1; then
  exit 0
fi

gh api --method POST "repos/${GITHUB_REPOSITORY}/labels" \
  --field name=skip-changelog \
  --field color=ededed \
  --field "description=Exclude internal-only changes from public release notes" \
  >/dev/null
