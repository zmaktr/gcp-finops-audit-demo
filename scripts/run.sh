#!/usr/bin/env bash
# Start the FastAPI backend (:8000) and the Vite dev server (:5173). Ctrl+C stops both.
set -euo pipefail
cd "$(dirname "$0")/.."
export PYTHONPATH=

(cd backend && .venv/bin/python -m uvicorn gcp_finops_audit.api:app --port 8000) &
API_PID=$!
trap 'kill $API_PID 2>/dev/null || true' EXIT INT TERM

echo "API:       http://localhost:8000/api/health  (docs: /docs, report: /api/report.html)"
echo "Dashboard: http://localhost:5173"
cd frontend && npm run dev
