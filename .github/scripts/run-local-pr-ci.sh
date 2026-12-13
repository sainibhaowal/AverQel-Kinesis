#!/usr/bin/env bash
set -euo pipefail

cd "$(git rev-parse --show-toplevel)"
# The isolated pre-push hook owns the formatting checks and the backend unit
# suite (see the pre-push stage in .pre-commit-config.yaml).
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
