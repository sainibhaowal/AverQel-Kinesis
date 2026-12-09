#!/usr/bin/env bash
set -euo pipefail

cd "$(git rev-parse --show-toplevel)"
# The isolated hook owns the formatting checks and the backend unit suite.
skip_precommit=false
for argument in "$@"; do
  case "$argument" in
    --fast) ;;
    --skip-pre-commit) skip_precommit=true ;;
    *) echo "Unsupported option: $argument" >&2; exit 2 ;;
  esac
done
if [[ "$skip_precommit" == false ]]; then
  echo 'Run pre-commit hooks and the backend test suite separately, or use the isolated pre-push hook.'
fi
actionlint
(
  cd backend
  export PATH="$PWD/.venv/bin:$PATH"
  for gate in ruff black mypy bandit pip-audit; do
    bash ../.github/scripts/run-backend-gate.sh "$gate"
  done
)
pnpm --dir frontend lint
pnpm --dir frontend test
pnpm --dir frontend build
pnpm --dir frontend audit --prod --audit-level high
pnpm --dir applications/desktop test
