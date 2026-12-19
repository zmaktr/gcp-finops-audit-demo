# GCP Cloud Cost Audit & FinOps Analyzer — synthetic reference demo
# `PYTHONPATH=` keeps globally-installed plugins (e.g. ROS) from leaking into pytest.

PY      := backend/.venv/bin/python
RUN_PY  := cd backend && PYTHONPATH= .venv/bin/python

.PHONY: setup backend-setup frontend-setup generate audit sample test api dev build preview clean

setup: backend-setup frontend-setup ## install everything

backend-setup:
	@if command -v uv >/dev/null 2>&1; then \
		cd backend && uv venv --python 3.12 .venv && uv pip install --python .venv/bin/python -e ".[dev]"; \
	else \
		cd backend && python3 -m venv .venv && .venv/bin/pip install -e ".[dev]"; \
	fi

frontend-setup:
	cd frontend && npm ci

generate: ## write synthetic billing export + inventory to backend/data/
	$(RUN_PY) -m gcp_finops_audit generate --out data

audit: ## run rules, write backend/reports/* and frontend/public/demo-data.json
	$(RUN_PY) -m gcp_finops_audit audit --data data --out reports

sample: generate audit ## refresh committed samples in reports/
	cp backend/reports/executive-report.html reports/sample-executive-report.html
	cp backend/reports/audit-report.json reports/sample-audit-report.json
	cp backend/reports/findings.csv reports/sample-findings.csv

test:
	$(RUN_PY) -m pytest -q

api: ## FastAPI on http://localhost:8000 (docs at /docs)
	$(RUN_PY) -m uvicorn gcp_finops_audit.api:app --reload --port 8000

dev: ## Vite dev server on http://localhost:5173
	cd frontend && npm run dev

build:
	cd frontend && npm run build

preview: build
	cd frontend && npm run preview

clean:
	rm -rf backend/data backend/reports frontend/dist backend/.pytest_cache
