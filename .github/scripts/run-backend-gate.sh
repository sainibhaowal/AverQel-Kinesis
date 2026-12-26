#!/usr/bin/env bash
set -euo pipefail

GATE="${1:?gate name is required}"

case "$GATE" in
  ruff)
    ruff check .
    ;;
  black)
    black --check .
    ;;
  mypy)
    mypy .
    ;;
  bandit)
    bandit -r app -q --severity-level medium --confidence-level high
    ;;
  pip-audit)
    # OSV is an external service. Retry only availability failures so a
    # temporary outage does not fail the gate, while real findings remain
    # blocking and are returned immediately.
    max_attempts=4
    attempt=1
    while true; do
      set +e
      # Requirements are fully pinned. Audit the declared public versions
      # directly so the CPU-only Torch wheel's local ``+cpu`` build suffix
      # cannot make pip-audit fall back to the installed distribution.
      # GHSA-rr9w-vmjp-9cg9: Pillow 13.0.0 is the latest release (no patched
      # upstream release yet); ImageMath is not used anywhere in backend/app/.
      audit_output="$(pip-audit -s osv --disable-pip --no-deps --ignore-vuln GHSA-rr9w-vmjp-9cg9 -r requirements.txt 2>&1 && pip-audit -s osv --disable-pip --no-deps -r requirements-dev.txt 2>&1)"
      audit_status=$?
      set -e
      printf '%s\n' "$audit_output"

      if [ "$audit_status" -eq 0 ]; then
        break
      fi

      if ! grep -Eiq 'ServiceError|HTTP (429|500|502|503|504)|timed out|timeout|connection (reset|error)' <<<"$audit_output"; then
        exit "$audit_status"
      fi

      if [ "$attempt" -ge "$max_attempts" ]; then
        echo "::error::pip-audit service was unavailable after $max_attempts attempts"
        exit "$audit_status"
      fi

      delay=$((5 * 2 ** (attempt - 1)))
      echo "::warning::pip-audit service unavailable; retrying in ${delay}s (attempt $((attempt + 1))/$max_attempts)"
      sleep "$delay"
      attempt=$((attempt + 1))
    done
    ;;
  *)
    echo "Unknown backend gate: $GATE" >&2
    exit 2
    ;;
esac
