"""Billing-export aggregation helpers.

GCP bills GKE worker nodes and persistent disks under the *Compute Engine*
service. For a FinOps view we re-categorize rows into the categories that
engineering teams actually reason about:

* rows labelled ``goog-k8s-cluster-name`` -> ``Kubernetes Engine (GKE)``
* PD capacity / snapshot SKUs (non-GKE)  -> ``Persistent Disk``
"""

from __future__ import annotations

from collections import defaultdict
from typing import Any, Iterable

GKE = "Kubernetes Engine (GKE)"
PD = "Persistent Disk"

SERVICE_ORDER = [
    "Kubernetes Engine (GKE)",
    "BigQuery",
    "Cloud Run",
    "Cloud SQL",
    "Compute Engine",
    "Persistent Disk",
    "Cloud Storage",
    "Networking",
]


def service_category(row: dict[str, Any]) -> str:
    labels = row.get("labels") or {}
    svc = row["service_description"]
    if "goog-k8s-cluster-name" in labels or svc == "Kubernetes Engine":
        return GKE
    if svc == "Compute Engine":
        sku = row["sku_description"]
        if "PD Capacity" in sku or "PD Snapshot" in sku:
            return PD
        return "Compute Engine"
    return svc


def net_cost(row: dict[str, Any]) -> float:
    return row["cost"] + sum(c["amount"] for c in row.get("credits") or [])


def month_key(row: dict[str, Any]) -> str:
    return row["usage_start_time"][:7]  # YYYY-MM


def audit_month_iso(invoice_month: str) -> str:
    return f"{invoice_month[:4]}-{invoice_month[4:]}"


class BillingIndex:
    """Pre-aggregated views over billing rows used by rules and summaries."""

    def __init__(self, rows: Iterable[dict[str, Any]], audit_month: str):
        self.audit_month = audit_month_iso(audit_month)
        self.by_resource: dict[str, float] = defaultdict(float)
        self.by_resource_sku: dict[tuple[str, str], float] = defaultdict(float)
        self.by_service: dict[str, float] = defaultdict(float)
        self.gross_by_service: dict[str, float] = defaultdict(float)
        self.daily: dict[str, dict[str, float]] = defaultdict(lambda: defaultdict(float))
        self.monthly: dict[str, dict[str, float]] = defaultdict(lambda: defaultdict(float))
        self.month_gross = 0.0
        self.month_credits = 0.0
        self.resource_service: dict[str, str] = {}
        for r in rows:
            cat = service_category(r)
            nc = net_cost(r)
            day = r["usage_start_time"][:10]
            mk = month_key(r)
            self.daily[day][cat] += nc
            self.monthly[mk][cat] += nc
            if mk != self.audit_month:
                continue
            res = r["resource_name"]
            self.by_resource[res] += nc
            self.by_resource_sku[(res, r["sku_description"])] += nc
            self.by_service[cat] += nc
            self.gross_by_service[cat] += r["cost"]
            self.month_gross += r["cost"]
            self.month_credits += nc - r["cost"]
            self.resource_service[res] = cat

    # ---- lookups --------------------------------------------------------- #
    def resource_cost(self, name: str, sku_contains: str | Iterable[str] | None = None) -> float:
        if sku_contains is None:
            return self.by_resource.get(name, 0.0)
        needles = [sku_contains] if isinstance(sku_contains, str) else list(sku_contains)
        return sum(v for (res, sku), v in self.by_resource_sku.items()
                   if res == name and any(n in sku for n in needles))

    def resources_cost(self, names: Iterable[str]) -> float:
        return sum(self.by_resource.get(n, 0.0) for n in names)

    @property
    def total_monthly(self) -> float:
        return sum(self.by_service.values())

    def services(self) -> list[str]:
        known = [s for s in SERVICE_ORDER if s in self.by_service]
        extra = sorted(s for s in self.by_service if s not in SERVICE_ORDER)
        return known + extra
