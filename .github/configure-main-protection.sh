#!/usr/bin/env bash
set -euo pipefail

repository="${GITHUB_REPOSITORY:-}"
token="${GH_TOKEN:-${GITHUB_TOKEN:-}}"

if [[ ! "$repository" =~ ^[A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+$ ]]; then
  echo 'Set GITHUB_REPOSITORY to OWNER/REPOSITORY.' >&2
  exit 2
fi
if [[ -z "$token" ]]; then
  echo 'Set GH_TOKEN to a repository administrator token with branch-protection write access.' >&2
  exit 2
fi
if ! command -v curl >/dev/null 2>&1; then
  echo 'curl is required.' >&2
  exit 2
fi

response_file="$(mktemp)"
trap 'rm -f "$response_file"' EXIT
status="$(curl --silent --show-error \
  --output "$response_file" \
  --write-out '%{http_code}' \
  --request PUT \
  --url "https://api.github.com/repos/${repository}/branches/main/protection" \
  --header 'Accept: application/vnd.github+json' \
  --header "Authorization: Bearer ${token}" \
  --header 'X-GitHub-Api-Version: 2022-11-28' \
  --header 'Content-Type: application/json' \
  --data @- <<'JSON'
{
  "required_status_checks": {
    "strict": true,
    "contexts": ["CI Passed"]
  },
  "enforce_admins": true,
  "required_pull_request_reviews": {
    "dismiss_stale_reviews": true,
    "require_code_owner_reviews": false,
    "required_approving_review_count": 1,
    "require_last_push_approval": true
  },
  "restrictions": null,
  "required_linear_history": true,
  "allow_force_pushes": false,
  "allow_deletions": false,
  "block_creations": false,
  "required_conversation_resolution": true
}
JSON
)"

if [[ "$status" != 200 ]]; then
  echo "GitHub rejected branch-protection configuration (HTTP ${status})." >&2
  cat "$response_file" >&2
  exit 1
fi

echo "Configured protection for ${repository}:main. Required status check: CI Passed."
