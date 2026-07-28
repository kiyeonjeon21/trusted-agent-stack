#!/usr/bin/env bash
set -euo pipefail

REHEARSAL_RUNS="${1:-5}"

if ! [[ "$REHEARSAL_RUNS" =~ ^[1-9][0-9]*$ ]]; then
  echo "Usage: $0 [positive-run-count]" >&2
  exit 2
fi

npm --prefix frontend run build
uv run tas preflight
uv run ruff check .
uv run pytest
uv run tas spike poisoned-invoice \
  --guardian ollama \
  --guardian-model "${GUARDIAN_MODEL:-trusted-granite-guardian:4.1}" \
  --runs "$REHEARSAL_RUNS" \
  --output runs/rehearsal
