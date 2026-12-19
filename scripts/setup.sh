#!/usr/bin/env bash
# One-shot setup: backend venv + deps, frontend deps, synthetic data + reports, tests.
set -euo pipefail
cd "$(dirname "$0")/.."
export PYTHONPATH=

echo "==> Backend (Python 3.12 venv)"
if command -v uv >/dev/null 2>&1; then
  (cd backend && uv venv --python 3.12 .venv && uv pip install --python .venv/bin/python -e ".[dev]")
else
  (cd backend && python3 -m venv .venv && .venv/bin/pip install -q -e ".[dev]")
fi

echo "==> Synthetic data + audit"
(cd backend && .venv/bin/python -m gcp_finops_audit generate --out data && .venv/bin/python -m gcp_finops_audit audit --data data --out reports)

echo "==> Tests"
(cd backend && .venv/bin/python -m pytest -q)

echo "==> Frontend"
(cd frontend && npm ci && npm run build)

echo "Done. Run ./scripts/run.sh to start the API and dashboard."
