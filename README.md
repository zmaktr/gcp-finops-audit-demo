# GCP Cloud Cost Audit & FinOps Analyzer

> **⚠️ SYNTHETIC REFERENCE DEMO.** Everything in this repository (billing rows, projects, resources, findings, savings figures and reports) is generated from a **synthetic ~$18,000/month SaaS GCP billing dataset**. It is **not** a real client, case study or engagement result. Prices are illustrative list prices, so check them against official GCP pricing before using any figure in a real context.

An interactive reference build of a **14-day GCP cost audit**. It produces a BigQuery-export-shaped billing dataset with planted waste. A rules engine then finds and quantifies the savings, and the results are served through a FastAPI API, a CLI and a React dashboard. It also generates a print-ready executive report.

![Dashboard overview](docs/screenshots/dashboard-overview.png)

---

## Problem

A typical Series A/B SaaS company spends $10–50K/month on GCP and has nobody who owns cost. The waste is spread across services and doesn't show up on any single dashboard:

- Cloud Run services kept warm with `min-instances` that serve almost no traffic.
- GKE node pools sized for a launch-day peak that never arrived.
- Cloud SQL primaries running at 10% CPU.
- BigQuery dashboards that do a full scan of an unpartitioned table every few hours.
- Disks and snapshots that outlive the VMs they belonged to.

The billing console shows what you spent. It doesn't tell you **what to change, how much each change saves, or in what order to do it**.

## What it does

1. **Generates** a deterministic, seeded synthetic dataset:
   - 91 days of daily billing rows in the shape of the GCP BigQuery billing export (`invoice_month`, `usage_start_time`, `project_id`, `service_description`, `sku_description`, `resource_name`, `labels`, `location_region`, `usage_amount`, `usage_unit`, `cost`, `credits`).
   - A companion **resource inventory** with utilization and config metadata: CPU/memory utilization, request counts, min instances, disk attachment state, snapshot age, BigQuery partitioning/clustering, bytes scanned and slot usage.
2. **Audits** the data with 13 rules. Each finding comes with evidence, a recommendation, CLI-level remediation steps, monthly/annual savings, severity, effort and confidence.
3. **Plans** the work as a **14-day remediation plan**:
   - Days 1–3: quick wins
   - Days 4–7: rightsizing and tuning
   - Days 8–14: strategic changes
4. **Serves** the results over a FastAPI API and in a React dashboard.
5. **Exports** a standalone HTML executive report that prints cleanly to PDF.

## Key features

- **Realistic billing semantics.** GKE nodes and persistent disks are billed under *Compute Engine*, the same as in a real export. The analyzer re-categorizes them using `goog-k8s-*` labels and PD SKUs. Credits are included: sustained-use discounts and the GKE free tier.
- **No double counting.** Rules run in a fixed order and *claim* the resources they flag. The BigQuery Editions recommendation is calculated on the on-demand spend that is **left after** the partitioning, clustering and query fixes.
- **Honest negatives.** Some resources are healthy but look close to the thresholds, such as `staging-mysql` (low average CPU, spiky p95) and `prod-gke/highmem-pool`. They are intentionally **not** flagged, and tests check this.
- **Dashboard:**
  - KPI cards
  - Spend-vs-savings chart by service
  - Daily/monthly stacked trend chart
  - Filterable and sortable findings table
  - Finding detail drawer
  - Interactive 14-day plan
  - Report preview and download
- **Works offline.** If the API is unreachable, the dashboard falls back to a bundled `demo-data.json` snapshot. In that mode it builds the same executive report in the browser.
- **Zero runtime network calls and no secrets.** The deps are FastAPI, Uvicorn, Pydantic and the Python standard library (no pandas).

## Architecture

```mermaid
flowchart LR
    G["Synthetic generator<br/>(seeded, deterministic)"] --> B[("Billing export rows<br/>BigQuery export schema")]
    G --> I[("Resource inventory<br/>utilization & config")]
    B --> X["Billing index<br/>net cost · re-categorisation<br/>GKE / PD"]
    X --> R["Audit rules engine<br/>13 rules · claim set"]
    I --> R
    R --> S["Summary · findings ·<br/>14-day plan · timeseries"]
    S --> API["FastAPI<br/>/api/*"]
    S --> CLI["CLI<br/>generate / audit"]
    CLI --> J["audit-report.json<br/>findings.csv"]
    CLI --> H["Executive report<br/>(standalone HTML → PDF)"]
    CLI --> SNAP["frontend/public/<br/>demo-data.json"]
    API --> UI["React + Vite dashboard"]
    SNAP -. "fallback when API is offline" .-> UI
    API --> H
    UI --> H2["Client-side report<br/>(same HTML)"]
```

## Audit rules

| ID prefix | Rule | Service | Detection logic | Effort → Phase |
|---|---|---|---|---|
| `CR-IDLE` | Idle Cloud Run service with always-on min instances | Cloud Run | `min_instances ≥ 1` AND < 50 requests per min-instance-hour AND avg CPU < 5% | low → Days 1-3 |
| `CR-SIZE` | Over-provisioned Cloud Run CPU/memory | Cloud Run | avg CPU < 20% AND avg memory < 25% on ≥ 2 vCPU; resize to ~60% utilization | medium → Days 4-7 |
| `GKE-NP` | Over-provisioned GKE node pool | GKE | nodes needed = ⌈nodes × max(CPU req %, mem req %) / 70%⌉ < current; non-prod pools evaluated for Spot | medium → Days 4-7 |
| `CE-IDLE` | Idle Compute Engine VM | Compute Engine | avg CPU < 5% AND p95 CPU < 15% AND network < 1 Mbps | low → Days 1-3 |
| `CE-SIZE` | Over-provisioned VM | Compute Engine | avg CPU < 20% AND p95 < 50% AND memory < 40%; smallest shape keeping p95 ≤ 60% | medium → Days 4-7 |
| `PD-UNATT` | Unattached persistent disk | Persistent Disk | no attached users for ≥ 30 days | low → Days 1-3 |
| `PD-SNAP` | Old snapshots without retention policy | Persistent Disk | snapshots > 90 days with no schedule (70% incremental reclaim factor) | low → Days 1-3 |
| `SQL-SIZE` | Over-provisioned Cloud SQL | Cloud SQL | avg CPU < 30% AND p95 < 50% AND memory < 50%; target keeps p95 ≤ 60%, memory ≥ 1.5× used | medium → Days 4-7 |
| `BQ-PART` | Unpartitioned table scanned by date-filtered queries | BigQuery | recurring workload filters on a date window, but the table has no partitioning | high → Days 8-14 |
| `BQ-CLUS` | Partitioned table missing clustering | BigQuery | workload filters on unclustered columns; reduction from sampled selectivity | medium → Days 4-7 |
| `BQ-SCAN` | Expensive `SELECT *` scans | BigQuery | > 20% of a workload's bytes come from `SELECT *` reading unused columns | medium → Days 4-7 |
| `BQ-STALE` | Unread tables kept in active storage | BigQuery | not read for ≥ 90 days but rebuilt daily (so it never ages into long-term storage) | low → Days 1-3 |
| `BQ-SLOT` | On-demand vs. Editions autoscaling | BigQuery | residual on-demand cost vs. avg slots × hours × $0.04 × 1.25 overhead; flag if ≥ 10% cheaper | high → Days 8-14 |

Severity is based on monthly savings: **high** ≥ $500, **medium** ≥ $150, **low** < $150. Every threshold and assumption is a named constant in [`rules.py`](backend/gcp_finops_audit/rules.py) or [`pricing.py`](backend/gcp_finops_audit/pricing.py).

## Tech stack

| Layer | Tech |
|---|---|
| Analyzer / API | Python 3.12, FastAPI, Uvicorn, Pydantic v2, standard library only (no pandas) |
| Tests | pytest, FastAPI `TestClient` (httpx) |
| Dashboard | React 18, TypeScript 5.6, Vite 5.4, Recharts 3, hand-written CSS |
| Report | Standalone HTML with inline CSS and inline SVG, plus `@media print` rules |

## Repository structure

```
.
├── backend/
│   ├── gcp_finops_audit/
│   │   ├── generator.py   # synthetic billing export + resource inventory (seeded)
│   │   ├── pricing.py     # illustrative list prices & assumptions
│   │   ├── billing.py     # aggregation, net cost, GKE/PD re-categorisation
│   │   ├── rules.py       # 13 audit rules, Finding model, 14-day phases
│   │   ├── analysis.py    # summary, services, plan, timeseries
│   │   ├── report.py      # standalone HTML executive report
│   │   ├── api.py         # FastAPI app
│   │   └── cli.py         # `python -m gcp_finops_audit generate|audit`
│   ├── tests/             # 34 pytest tests
│   └── pyproject.toml / requirements.txt
├── frontend/
│   ├── public/demo-data.json   # static snapshot written by the CLI (fallback data)
│   └── src/                    # App, components/, api.ts, reportHtml.ts, styles.css
├── reports/               # committed sample outputs (HTML report, JSON, CSV)
├── docs/screenshots/      # dashboard & report screenshots
├── docs/sample-billing-rows.csv
├── scripts/setup.sh, scripts/run.sh
├── Makefile
└── LICENSE (MIT)
```

## Local setup

### Prerequisites

- Python **3.12** (3.11+ works). [`uv`](https://docs.astral.sh/uv/) is optional but faster.
- Node **18+** and npm 9+. Vite 5 is pinned because it still supports Node 18.

To do everything in one step, run `./scripts/setup.sh`, then `./scripts/run.sh`. The steps below do the same thing manually.

### 1. Backend: create a venv and install

```bash
cd backend
uv venv --python 3.12 .venv            # or: python3 -m venv .venv
uv pip install --python .venv/bin/python -e ".[dev]"   # or: .venv/bin/pip install -e ".[dev]"
source .venv/bin/activate
```

### 2. Generate synthetic data and run the audit (CLI)

```bash
python -m gcp_finops_audit generate --out data/
python -m gcp_finops_audit audit --data data/ --out reports/
```

The `audit` command writes these files:

- `reports/audit-report.json`: the full audit (meta, summary, services, findings, plan, timeseries, rules).
- `reports/executive-report.html`: the standalone executive report.
- `reports/findings.csv`
- `../frontend/public/demo-data.json`: the static snapshot the dashboard uses offline. Use `--snapshot PATH` to write it somewhere else, or `--no-snapshot` to skip it.

`make sample` copies the report files into the root `reports/` folder as committed samples.

### 3. Run the API

```bash
uvicorn gcp_finops_audit.api:app --reload --port 8000
```

| Endpoint | Description |
|---|---|
| `GET /api/health` | status, version, audit month |
| `GET /api/summary` | meta + KPI summary |
| `GET /api/services` | spend / savings by service |
| `GET /api/findings?service=&severity=&effort=&phase=&sort=savings\|severity\|service` | filtered findings |
| `GET /api/findings/{id}` | single finding |
| `GET /api/plan` · `GET /api/rules` | 14-day plan · rule catalog |
| `GET /api/timeseries?granularity=daily\|monthly\|both` | spend trend by service |
| `GET /api/report.json` | full audit payload (same shape as `demo-data.json`) |
| `GET /api/report.html[?download=true]` | executive report (print → PDF) |

Interactive API docs are at http://localhost:8000/docs.

CORS allows requests from `localhost:5173` and `localhost:4173`. To allow more origins, set `CORS_ORIGINS=https://a,https://b`. Set `FINOPS_DATA_DIR=data` to serve a dataset from disk instead of generating one in memory.

### 4. Run the tests

```bash
cd backend && pytest -q        # 34 passed
```

The tests cover:

- generator determinism and the ~$18K total
- billing-export shape and GKE re-categorization
- that every rule detects its planted waste and leaves healthy resources alone
- `annual = 12 × monthly`
- severity thresholds and 14-day phase assignment
- summary and service reconciliation
- every API endpoint, its filters and CORS
- the disclaimer and sections in the HTML report
- the CLI end-to-end

> If your shell exports a global `PYTHONPATH` (ROS, for example), run tests with `PYTHONPATH= pytest`. The Makefile already does this.

### 5. Frontend

```bash
cd frontend
npm ci                         # installs from the committed package-lock.json
cp .env.example .env.local     # optional; VITE_API_BASE defaults to http://localhost:8000
npm run dev                    # http://localhost:5173
npm run build                  # type-check (tsc -b) + production build → dist/
npm run preview                # serve dist/ on http://localhost:4173
```

Deep links: `#overview`, `#findings`, `#plan`, `#finding=BQ-PART-001`.

### 6. Static / standalone mode

If the API isn't running, the dashboard loads `/demo-data.json`, and an orange **"Static demo data"** pill appears in the header. All views still work. **Open report** and **Download HTML** then build the executive report in the browser from the snapshot. That output matches the backend's HTML apart from one note saying it was generated client-side. So `npm run build` gives you a fully static site that you can host anywhere (GitHub Pages, Netlify, S3).

To create a PDF, open the report and choose **Print → Save as PDF**. The print CSS sets A4 pages, avoids page breaks inside cards and keeps chart colors. The sample prints to 10 pages.

## Sample output (synthetic)

Output of `python -m gcp_finops_audit audit` with the default seed (`20261130`), audit month **November 2026**:

| Metric | Value |
|---|---|
| Total monthly spend (net) | **$17,998.98** (gross $19,044.12, credits −$1,045.14) |
| Identified savings | **$6,068.38 / month** |
| Annualized savings | **$72,820.56 / year** |
| Savings potential | **33.7%** → $11,930.60/month after the plan |
| Findings | 23 (3 high · 12 medium · 8 low) |
| Billing rows / resources | 15,399 rows · 134 resources · 91 days |

| Phase | Actions | Monthly savings | Annual |
|---|---|---|---|
| Days 1-3 · Quick wins | 13 | $1,758.27 | $21,099 |
| Days 4-7 · Medium-effort optimizations | 8 | $3,067.12 | $36,805 |
| Days 8-14 · Strategic changes | 2 | $1,242.99 | $14,916 |

| Service | Spend / mo | Savings / mo | Reducible |
|---|---|---|---|
| Cloud Run | $3,359.95 | $832.47 | 24.8% |
| BigQuery | $3,265.29 | $1,884.21 | 57.7% |
| Kubernetes Engine (GKE) | $3,172.67 | $1,042.04 | 32.8% |
| Cloud SQL | $2,820.72 | $1,062.44 | 37.7% |
| Cloud Storage | $1,475.17 | — | — |
| Compute Engine | $1,420.19 | $598.45 | 42.1% |
| Persistent Disk | $1,363.58 | $648.77 | 47.6% |
| Networking | $1,121.40 | — | — |

The top three findings are:

- `BQ-PART-001`: unpartitioned `events_raw` is fully scanned by a dashboard (**$852/mo**).
- `SQL-SIZE-001`: a 16-vCPU Cloud SQL primary runs at 27% p95 CPU (**$778/mo**).
- `GKE-NP-001`: the prod general pool can shrink from 8 to 5 nodes (**$701/mo**).

Sample artifacts: [`reports/sample-executive-report.html`](reports/sample-executive-report.html) · [`reports/sample-audit-report.json`](reports/sample-audit-report.json) · [`reports/sample-findings.csv`](reports/sample-findings.csv) · [`docs/sample-billing-rows.csv`](docs/sample-billing-rows.csv)

### Screenshots

| | |
|---|---|
| ![Overview](docs/screenshots/dashboard-overview.png) | ![Findings](docs/screenshots/findings-table.png) |
| ![Finding detail](docs/screenshots/finding-detail.png) | ![14-day plan](docs/screenshots/remediation-plan.png) |
| ![Executive report](docs/screenshots/executive-report.png) | ![Static fallback](docs/screenshots/static-fallback.png) |

A narrow-viewport view is in [`docs/screenshots/mobile-overview.png`](docs/screenshots/mobile-overview.png).

## Limitations & assumptions

- **The data is synthetic.** The waste was planted on purpose, which is why every rule fires. A real environment produces a different mix.
- **Prices are illustrative.** They are us-central1 list prices, with no committed-use discounts or negotiated rates.
- **Savings are estimates** built on stated heuristics: target utilization, a 70% reclaim factor for incremental snapshots, a 90% partition-pruning haircut, an assumed 60% Spot discount, and 1.25× autoscaler overhead. Validate each change with load tests and monitoring before relying on it.
- **Inventory metrics are pre-aggregated.** In a real audit they would come from Cloud Monitoring, Cloud Asset Inventory, Recommender and `INFORMATION_SCHEMA.JOBS`.

## Portfolio summary

*Synthetic reference build. It is not a client engagement, and all figures come from generated data.*

- **Problem:** A SaaS company spending about $18K/month on GCP has no clear view of where money is wasted across Cloud Run, GKE, BigQuery, Cloud SQL, Compute Engine and Persistent Disk. It also has no prioritized plan to fix it.
- **Architecture:** A seeded generator produces a BigQuery-billing-export-shaped dataset and a resource inventory. A Python rules engine with 13 rules, resource claiming and no double counting turns these into findings. Results are served through FastAPI and a CLI to a React/TypeScript dashboard, plus a standalone, print-to-PDF executive report with a 14-day remediation plan. 34 automated tests cover it.
- **Measured output (on the synthetic dataset):**
  - $17,999/month baseline
  - 23 findings
  - **$6,068/month ($72,821/year, 33.7%)** identified savings
  - $1,758/month of it in days 1–3 quick wins

## License

[MIT](LICENSE) © Denode Systems. This is a synthetic reference demo; see the disclaimer at the top.
