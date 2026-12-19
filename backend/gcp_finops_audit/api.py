"""FastAPI service exposing the synthetic audit.

Run:  uvicorn gcp_finops_audit.api:app --reload --port 8000
"""

from __future__ import annotations

import os
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any, Literal

from fastapi import FastAPI, HTTPException, Query, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import HTMLResponse

from . import DISCLAIMER, __version__
from .analysis import run_audit
from .generator import DEFAULT_SEED, generate, load_dataset
from .report import render_report_html

DEFAULT_ORIGINS = [
    "http://localhost:5173", "http://127.0.0.1:5173",  # vite dev
    "http://localhost:4173", "http://127.0.0.1:4173",  # vite preview
]


def build_audit() -> dict[str, Any]:
    """Load ``$FINOPS_DATA_DIR`` if set, else generate the deterministic synthetic dataset in memory."""
    data_dir = os.environ.get("FINOPS_DATA_DIR")
    if data_dir and (Path(data_dir) / "billing_export.csv").exists():
        return run_audit(load_dataset(data_dir))
    return run_audit(generate(seed=int(os.environ.get("FINOPS_SEED", DEFAULT_SEED))))


def create_app(audit: dict[str, Any] | None = None) -> FastAPI:
    @asynccontextmanager
    async def lifespan(app: FastAPI):
        app.state.audit = audit or build_audit()
        app.state.report_html = render_report_html(app.state.audit)
        yield

    app = FastAPI(
        title="GCP Cloud Cost Audit & FinOps Analyzer (Synthetic Reference Demo)",
        version=__version__,
        description=DISCLAIMER,
        lifespan=lifespan,
    )
    extra = [o.strip() for o in os.environ.get("CORS_ORIGINS", "").split(",") if o.strip()]
    app.add_middleware(CORSMiddleware, allow_origins=DEFAULT_ORIGINS + extra,
                       allow_methods=["GET"], allow_headers=["*"])

    def A(request: Request) -> dict[str, Any]:
        return request.app.state.audit

    @app.get("/api/health")
    def health(request: Request):
        a = A(request)
        return {"status": "ok", "version": __version__, "synthetic": True,
                "audit_month": a["summary"]["audit_month"], "findings": len(a["findings"])}

    @app.get("/api/summary")
    def summary(request: Request):
        a = A(request)
        return {"meta": a["meta"], "summary": a["summary"]}

    @app.get("/api/services")
    def services(request: Request):
        return A(request)["services"]

    @app.get("/api/findings")
    def findings(
        request: Request,
        service: str | None = Query(None, description="exact service category, e.g. 'Cloud Run'"),
        severity: Literal["high", "medium", "low"] | None = None,
        effort: Literal["low", "medium", "high"] | None = None,
        phase: Literal["quick-wins", "optimize", "strategic"] | None = None,
        sort: Literal["savings", "severity", "service"] = "savings",
    ):
        items = A(request)["findings"]
        if service:
            items = [f for f in items if f["service"].lower() == service.lower()]
        if severity:
            items = [f for f in items if f["severity"] == severity]
        if effort:
            items = [f for f in items if f["effort"] == effort]
        if phase:
            items = [f for f in items if f["phase"]["id"] == phase]
        order = {"high": 0, "medium": 1, "low": 2}
        if sort == "severity":
            items = sorted(items, key=lambda f: (order[f["severity"]], -f["monthly_savings"]))
        elif sort == "service":
            items = sorted(items, key=lambda f: (f["service"], -f["monthly_savings"]))
        else:
            items = sorted(items, key=lambda f: -f["monthly_savings"])
        return {"count": len(items), "total_monthly_savings": round(sum(f["monthly_savings"] for f in items), 2),
                "findings": items}

    @app.get("/api/findings/{finding_id}")
    def finding(request: Request, finding_id: str):
        for f in A(request)["findings"]:
            if f["id"].lower() == finding_id.lower():
                return f
        raise HTTPException(404, f"finding {finding_id} not found")

    @app.get("/api/plan")
    def plan(request: Request):
        return A(request)["plan"]

    @app.get("/api/rules")
    def rules(request: Request):
        return A(request)["rules"]

    @app.get("/api/timeseries")
    def timeseries(request: Request, granularity: Literal["daily", "monthly", "both"] = "both"):
        ts = A(request)["timeseries"]
        if granularity == "both":
            return ts
        return {"services": ts["services"], granularity: ts[granularity]}

    @app.get("/api/report.json")
    def report_json(request: Request):
        return A(request)

    @app.get("/api/report.html", response_class=HTMLResponse)
    def report_html(request: Request, download: bool = False):
        headers = {"Content-Disposition": 'attachment; filename="gcp-finops-executive-report.html"'} if download else None
        return HTMLResponse(request.app.state.report_html, headers=headers)

    return app


app = create_app()
