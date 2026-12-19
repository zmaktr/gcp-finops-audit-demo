"""Audit pipeline: billing index + rules -> summary, findings, plan, timeseries."""

from __future__ import annotations

from collections import Counter
from typing import Any

from . import DISCLAIMER, __version__
from .billing import BillingIndex
from .generator import Dataset
from .rules import PHASES, Finding, rules_catalog, run_rules

SEVERITIES = ["high", "medium", "low"]
EFFORTS = ["low", "medium", "high"]


def _r(x: float) -> float:
    return round(x, 2)


def compute_summary(billing: BillingIndex, findings: list[Finding], meta: dict[str, Any]) -> dict[str, Any]:
    total = billing.total_monthly
    monthly_savings = sum(f.monthly_savings for f in findings)
    sev = Counter(f.severity for f in findings)
    eff = Counter(f.effort for f in findings)
    quick = sum(f.monthly_savings for f in findings if f.phase["id"] == "quick-wins")
    return {
        "audit_month": billing.audit_month,
        "window_start": meta["window_start"],
        "window_end": meta["window_end"],
        "currency": meta.get("currency", "USD"),
        "total_monthly_spend": _r(total),
        "gross_monthly_cost": _r(billing.month_gross),
        "monthly_credits": _r(billing.month_credits),
        "total_monthly_savings": _r(monthly_savings),
        "total_annual_savings": _r(monthly_savings * 12),
        "savings_pct": round(100 * monthly_savings / total, 1) if total else 0.0,
        "optimized_monthly_spend": _r(total - monthly_savings),
        "quick_win_monthly_savings": _r(quick),
        "findings_count": len(findings),
        "findings_by_severity": {s: sev.get(s, 0) for s in SEVERITIES},
        "findings_by_effort": {e: eff.get(e, 0) for e in EFFORTS},
        "top_finding_ids": [f.id for f in findings[:5]],
    }


def compute_services(billing: BillingIndex, findings: list[Finding]) -> list[dict[str, Any]]:
    out = []
    total = billing.total_monthly
    for svc in billing.services():
        spend = billing.by_service[svc]
        svc_f = [f for f in findings if f.service == svc]
        sav = sum(f.monthly_savings for f in svc_f)
        out.append({
            "service": svc,
            "monthly_spend": _r(spend),
            "share_pct": round(100 * spend / total, 1) if total else 0.0,
            "monthly_savings": _r(sav),
            "annual_savings": _r(sav * 12),
            "savings_pct": round(100 * sav / spend, 1) if spend else 0.0,
            "findings_count": len(svc_f),
        })
    return out


def compute_plan(findings: list[Finding]) -> list[dict[str, Any]]:
    plan = []
    for ph in PHASES:
        items = [f for f in findings if f.phase["id"] == ph["id"]]
        sav = sum(f.monthly_savings for f in items)
        plan.append({
            **ph,
            "finding_ids": [f.id for f in items],
            "monthly_savings": _r(sav),
            "annual_savings": _r(sav * 12),
            "tasks": [{"finding_id": f.id, "title": f.title, "service": f.service, "severity": f.severity,
                       "monthly_savings": f.monthly_savings, "action": f.recommendation} for f in items],
        })
    return plan


def compute_timeseries(billing: BillingIndex) -> dict[str, Any]:
    services = billing.services()
    daily = []
    for day in sorted(billing.daily):
        vals = billing.daily[day]
        row = {"date": day, "total": _r(sum(vals.values()))}
        row.update({s: _r(vals.get(s, 0.0)) for s in services})
        daily.append(row)
    monthly = []
    for m in sorted(billing.monthly):
        vals = billing.monthly[m]
        row = {"month": m, "total": _r(sum(vals.values()))}
        row.update({s: _r(vals.get(s, 0.0)) for s in services})
        monthly.append(row)
    return {"services": services, "daily": daily, "monthly": monthly}


def run_audit(ds: Dataset) -> dict[str, Any]:
    """Run the full audit and return a JSON-serialisable result."""
    billing = BillingIndex(ds.rows, ds.meta["audit_month"])
    findings = run_rules(billing, ds.inventory)
    return {
        "meta": {
            "title": "GCP Cloud Cost Audit & FinOps Analyzer",
            "synthetic": True,
            "disclaimer": DISCLAIMER,
            "dataset": "Synthetic ~$18,000/month SaaS GCP billing export (BigQuery export schema) + resource inventory",
            "version": __version__,
            "seed": ds.meta["seed"],
            "generated_for": ds.meta["window_end"],
            "row_count": ds.meta["row_count"],
            "resource_count": ds.meta["resource_count"],
            "pricing_note": ds.meta["pricing_note"],
        },
        "summary": compute_summary(billing, findings, ds.meta),
        "services": compute_services(billing, findings),
        "findings": [f.to_dict() for f in findings],
        "plan": compute_plan(findings),
        "timeseries": compute_timeseries(billing),
        "rules": rules_catalog(),
    }
