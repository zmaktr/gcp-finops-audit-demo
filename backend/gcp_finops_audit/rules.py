"""Audit rules engine.

Each rule inspects the billing index (audit-month net cost per resource) plus the
resource inventory (utilization/configuration) and emits ``Finding`` objects with
quantified monthly savings, evidence, a recommendation and a slot in the 14-day
remediation plan.

Rules run in a fixed order and *claim* the resources they flag so that later rules
do not double-count savings on the same resource (e.g. an idle Cloud Run service is
not also reported as "oversized").
"""

from __future__ import annotations

import math
from dataclasses import asdict, dataclass, field
from typing import Any, Callable

from . import pricing as P
from .billing import GKE, PD, BillingIndex
from .generator import MACHINE_TYPES, vm_hourly_price

# --------------------------------------------------------------------------- #
# Model
# --------------------------------------------------------------------------- #

PHASES = [
    {"id": "quick-wins", "label": "Quick wins", "days": "Days 1-3", "start_day": 1, "end_day": 3,
     "description": "Low-effort, low-risk cleanups: delete or stop idle resources, remove always-on capacity nobody uses."},
    {"id": "optimize", "label": "Medium-effort optimizations", "days": "Days 4-7", "start_day": 4, "end_day": 7,
     "description": "Rightsizing and query tuning that need a load test, maintenance window or code review."},
    {"id": "strategic", "label": "Strategic changes", "days": "Days 8-14", "start_day": 8, "end_day": 14,
     "description": "Structural changes: table re-partitioning and pricing-model changes that need planning and sign-off."},
]
EFFORT_TO_PHASE = {"low": "quick-wins", "medium": "optimize", "high": "strategic"}
SEVERITY_THRESHOLDS = (("high", 500.0), ("medium", 150.0))  # monthly USD savings


def severity_for(monthly_savings: float) -> str:
    for sev, threshold in SEVERITY_THRESHOLDS:
        if monthly_savings >= threshold:
            return sev
    return "low"


def phase_for(effort: str) -> dict[str, Any]:
    pid = EFFORT_TO_PHASE[effort]
    return next(p for p in PHASES if p["id"] == pid)


@dataclass
class Finding:
    id: str
    rule_id: str
    title: str
    service: str
    resource: str
    project_id: str
    effort: str
    monthly_cost: float
    monthly_savings: float
    evidence: dict[str, Any]
    recommendation: str
    remediation_steps: list[str]
    confidence: str = "high"
    severity: str = ""
    annual_savings: float = 0.0
    savings_pct: float = 0.0
    phase: dict[str, Any] = field(default_factory=dict)

    def __post_init__(self) -> None:
        self.monthly_cost = round(self.monthly_cost, 2)
        self.monthly_savings = round(min(self.monthly_savings, self.monthly_cost), 2)
        self.annual_savings = round(self.monthly_savings * 12, 2)
        self.savings_pct = round(100 * self.monthly_savings / self.monthly_cost, 1) if self.monthly_cost else 0.0
        self.severity = severity_for(self.monthly_savings)
        ph = phase_for(self.effort)
        self.phase = {"id": ph["id"], "label": ph["label"], "days": ph["days"]}

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)


@dataclass
class RuleContext:
    billing: BillingIndex
    inventory: dict[str, Any]
    claimed: set[str] = field(default_factory=set)
    bq_query_savings: float = 0.0  # savings on on-demand analysis claimed by earlier BigQuery rules


@dataclass
class Rule:
    id: str
    prefix: str
    name: str
    service: str
    effort: str
    detects: str
    fn: Callable[[RuleContext, "Rule"], list[Finding]]


RULES: list[Rule] = []


def rule(id: str, prefix: str, name: str, service: str, effort: str, detects: str):
    def deco(fn):
        RULES.append(Rule(id, prefix, name, service, effort, detects, fn))
        return fn
    return deco


def _pct(x: float) -> float:
    return round(100 * x, 1)


# --------------------------------------------------------------------------- #
# Cloud Run
# --------------------------------------------------------------------------- #

CR_IDLE_REQ_PER_INSTANCE_HOUR = 50
CR_IDLE_MAX_CPU = 0.05
CR_ASSUMED_REQUEST_SECONDS = 0.5


@rule("cloud_run_idle_min_instances", "CR-IDLE", "Idle Cloud Run service with always-on min instances", "Cloud Run", "low",
      f"min_instances >= 1 AND requests per min-instance-hour < {CR_IDLE_REQ_PER_INSTANCE_HOUR} AND avg CPU < {int(CR_IDLE_MAX_CPU*100)}%")
def cloud_run_idle(ctx: RuleContext, r: Rule) -> list[Finding]:
    out = []
    for s in ctx.inventory["cloud_run_services"]:
        if s["min_instances"] < 1:
            continue
        rpih = s["requests_per_day"] / (s["min_instances"] * 24)
        if rpih >= CR_IDLE_REQ_PER_INSTANCE_HOUR or s["avg_cpu_utilization"] >= CR_IDLE_MAX_CPU:
            continue
        cost = ctx.billing.resource_cost(s["resource_name"])
        per_req = CR_ASSUMED_REQUEST_SECONDS * (s["cpu"] * P.CR_REQ_CPU_VCPU_SEC + s["memory_gib"] * P.CR_REQ_MEM_GIB_SEC)
        new_cost = s["requests_per_day"] * 30 * (per_req + P.CR_REQUESTS_PER_MILLION / 1e6)
        ctx.claimed.add(s["resource_name"])
        out.append(Finding(
            id="", rule_id=r.id, title=f"Idle Cloud Run service '{s['name']}' keeps {s['min_instances']} instances warm",
            service="Cloud Run", resource=s["name"], project_id=s["project"], effort=r.effort,
            monthly_cost=cost, monthly_savings=cost - new_cost,
            evidence={
                "min_instances": s["min_instances"], "vcpu_per_instance": s["cpu"], "memory_gib_per_instance": s["memory_gib"],
                "requests_per_day": s["requests_per_day"], "requests_per_min_instance_hour": round(rpih, 1),
                "avg_cpu_utilization_pct": _pct(s["avg_cpu_utilization"]), "billing_mode": s["billing_mode"],
                "estimated_cost_after_usd": round(new_cost, 2),
            },
            recommendation=("Set min-instances to 0 and switch to request-based billing (CPU only allocated during requests). "
                            "If the service has no remaining consumers, decommission it."),
            remediation_steps=[
                f"Confirm remaining callers of '{s['name']}' from request logs (last 30 days).",
                f"gcloud run services update {s['name']} --min-instances=0 --cpu-throttling --region={s['region']}",
                "Watch cold-start latency for 24h; add a startup CPU boost if p95 regresses.",
            ],
        ))
    return out


CR_TARGET_UTIL = 0.60


@rule("cloud_run_rightsizing", "CR-SIZE", "Over-provisioned Cloud Run CPU/memory", "Cloud Run", "medium",
      "avg CPU < 20% AND avg memory < 25% on a service with >= 2 vCPU; resize to reach ~60% utilization")
def cloud_run_rightsizing(ctx: RuleContext, r: Rule) -> list[Finding]:
    out = []
    for s in ctx.inventory["cloud_run_services"]:
        if s["resource_name"] in ctx.claimed or s["cpu"] < 2:
            continue
        if s["avg_cpu_utilization"] >= 0.20 or s["avg_memory_utilization"] >= 0.25:
            continue
        new_cpu = max(1, math.ceil(s["cpu"] * s["avg_cpu_utilization"] / CR_TARGET_UTIL))
        new_mem = max(0.5, 2 ** math.ceil(math.log2(max(s["memory_gib"] * s["avg_memory_utilization"] / CR_TARGET_UTIL, 0.5))))
        new_mem = max(new_mem, new_cpu * 0.5)
        if s["billing_mode"] == "instance":
            cpu_p, mem_p = P.CR_INST_CPU_VCPU_SEC, P.CR_INST_MEM_GIB_SEC
        else:
            cpu_p, mem_p = P.CR_REQ_CPU_VCPU_SEC, P.CR_REQ_MEM_GIB_SEC
        ratio = (new_cpu * cpu_p + new_mem * mem_p) / (s["cpu"] * cpu_p + s["memory_gib"] * mem_p)
        compute_cost = ctx.billing.resource_cost(s["resource_name"], ["CPU", "Memory"])
        cost = ctx.billing.resource_cost(s["resource_name"])
        ctx.claimed.add(s["resource_name"])
        out.append(Finding(
            id="", rule_id=r.id, title=f"Cloud Run '{s['name']}' is oversized ({s['cpu']} vCPU / {s['memory_gib']} GiB)",
            service="Cloud Run", resource=s["name"], project_id=s["project"], effort=r.effort,
            monthly_cost=cost, monthly_savings=compute_cost * (1 - ratio),
            evidence={
                "current_vcpu": s["cpu"], "current_memory_gib": s["memory_gib"],
                "avg_cpu_utilization_pct": _pct(s["avg_cpu_utilization"]),
                "avg_memory_utilization_pct": _pct(s["avg_memory_utilization"]),
                "avg_instances": s.get("avg_instances"), "recommended_vcpu": new_cpu, "recommended_memory_gib": new_mem,
            },
            recommendation=f"Resize to {new_cpu} vCPU / {new_mem:g} GiB and raise concurrency; validate with a load test.",
            remediation_steps=[
                "Run a 30-minute load test at 2x peak RPS against a tagged revision with the new size.",
                f"gcloud run services update {s['name']} --cpu={new_cpu} --memory={new_mem:g}Gi --region={s['region']}",
                "Shift traffic gradually (10% -> 50% -> 100%) and monitor p95 latency and OOM restarts.",
            ],
        ))
    return out


# --------------------------------------------------------------------------- #
# GKE
# --------------------------------------------------------------------------- #

GKE_TARGET_REQUEST_UTIL = 0.70


@rule("gke_node_pool_rightsizing", "GKE-NP", "Over-provisioned GKE node pool", "Kubernetes Engine (GKE)", "medium",
      "Nodes needed = ceil(nodes x max(CPU requested %, memory requested %) / 70%) is below current node count; "
      "non-prod pools also evaluated for Spot VMs")
def gke_node_pools(ctx: RuleContext, r: Rule) -> list[Finding]:
    out = []
    for np_ in ctx.inventory["gke_node_pools"]:
        peak_req = max(np_["cpu_requested_pct"], np_["memory_requested_pct"])
        needed = max(np_["min_nodes"], math.ceil(np_["node_count"] * peak_req / GKE_TARGET_REQUEST_UTIL))
        non_prod = np_["env"] != "prod" and not np_["spot"]
        if needed >= np_["node_count"] and not non_prod:
            continue
        cost = ctx.billing.resources_cost(np_["nodes"]) + ctx.billing.resources_cost(f"{n}-boot" for n in np_["nodes"])
        per_node = cost / np_["node_count"]
        removed = np_["node_count"] - needed
        savings = removed * per_node
        spot_savings = needed * per_node * P.SPOT_DISCOUNT_ASSUMED if non_prod else 0.0
        if savings + spot_savings <= 0:
            continue
        ctx.claimed.add(np_["resource_name"])
        rec = f"Reduce '{np_['pool']}' from {np_['node_count']} to {needed} nodes and enable cluster autoscaler (min {np_['min_nodes']})."
        steps = [
            "Review pod resource requests vs. actual usage (VPA recommendations) and fix over-requesting workloads.",
            f"gcloud container clusters update {np_['cluster']} --node-pool={np_['pool']} --enable-autoscaling "
            f"--min-nodes={np_['min_nodes']} --max-nodes={np_['node_count']}",
            "Cordon/drain surplus nodes respecting PodDisruptionBudgets; monitor pending pods for 48h.",
        ]
        if non_prod:
            rec += " As a non-production pool, move it to Spot VMs (assumed 60% discount; typical 60-91%)."
            steps.append("Create a Spot node pool for staging workloads and migrate with node selectors/taints.")
        out.append(Finding(
            id="", rule_id=r.id, title=f"GKE node pool '{np_['cluster']}/{np_['pool']}' is over-provisioned",
            service=GKE, resource=np_["resource_name"], project_id=np_["project"], effort=r.effort,
            monthly_cost=cost, monthly_savings=savings + spot_savings,
            evidence={
                "machine_type": np_["machine_type"], "node_count": np_["node_count"], "autoscaling_enabled": np_["autoscaling"],
                "avg_cpu_utilization_pct": _pct(np_["avg_cpu_utilization"]),
                "avg_memory_utilization_pct": _pct(np_["avg_memory_utilization"]),
                "cpu_requested_pct": _pct(np_["cpu_requested_pct"]), "memory_requested_pct": _pct(np_["memory_requested_pct"]),
                "recommended_node_count": needed, "cost_per_node_usd": round(per_node, 2),
                "spot_savings_usd": round(spot_savings, 2),
            },
            recommendation=rec, remediation_steps=steps,
        ))
    return out


# --------------------------------------------------------------------------- #
# Compute Engine
# --------------------------------------------------------------------------- #

@rule("compute_idle_vm", "CE-IDLE", "Idle Compute Engine VM", "Compute Engine", "low",
      "avg CPU < 5% AND p95 CPU < 15% AND avg network < 1 Mbps over the audit month")
def compute_idle(ctx: RuleContext, r: Rule) -> list[Finding]:
    out = []
    for vm in ctx.inventory["compute_instances"]:
        if vm["avg_cpu_utilization"] >= 0.05 or vm["p95_cpu_utilization"] >= 0.15 or vm["avg_network_mbps"] >= 1.0:
            continue
        cost = ctx.billing.resource_cost(vm["resource_name"])
        ctx.claimed.add(vm["resource_name"])
        out.append(Finding(
            id="", rule_id=r.id, title=f"Idle VM '{vm['name']}' ({vm['machine_type']}) running 24/7",
            service="Compute Engine", resource=vm["name"], project_id=vm["project"], effort=r.effort,
            monthly_cost=cost, monthly_savings=cost,
            evidence={
                "machine_type": vm["machine_type"], "avg_cpu_utilization_pct": _pct(vm["avg_cpu_utilization"]),
                "p95_cpu_utilization_pct": _pct(vm["p95_cpu_utilization"]), "avg_network_mbps": vm["avg_network_mbps"],
                "status": vm["status"],
            },
            recommendation="Snapshot the boot disk, stop the VM, and delete it after a 7-day grace period if nobody objects.",
            remediation_steps=[
                f"Confirm ownership via labels/audit logs; announce shutdown of '{vm['name']}' to the owning team.",
                f"gcloud compute disks snapshot {vm['name']}-boot --zone={vm['zone']}",
                f"gcloud compute instances stop {vm['name']} --zone={vm['zone']}  (delete after 7 days)",
            ],
        ))
    return out


VM_SIZES = [2, 4, 8, 16, 32]


@rule("compute_vm_rightsizing", "CE-SIZE", "Over-provisioned Compute Engine VM", "Compute Engine", "medium",
      "avg CPU < 20% AND p95 CPU < 50% AND memory < 40%; resize to the smallest shape keeping p95 CPU under 60%")
def compute_rightsizing(ctx: RuleContext, r: Rule) -> list[Finding]:
    out = []
    for vm in ctx.inventory["compute_instances"]:
        if vm["resource_name"] in ctx.claimed:
            continue
        if not (vm["avg_cpu_utilization"] < 0.20 and vm["p95_cpu_utilization"] < 0.50 and vm["avg_memory_utilization"] < 0.40):
            continue
        need = vm["vcpus"] * vm["p95_cpu_utilization"] / 0.60
        target_v = next((s for s in VM_SIZES if s >= need), vm["vcpus"])
        if target_v >= vm["vcpus"]:
            continue
        target_type = vm["machine_type"].rsplit("-", 1)[0] + f"-{target_v}"
        if target_type not in MACHINE_TYPES:
            continue
        ratio = vm_hourly_price(target_type) / vm_hourly_price(vm["machine_type"])
        cost = ctx.billing.resource_cost(vm["resource_name"])
        ctx.claimed.add(vm["resource_name"])
        out.append(Finding(
            id="", rule_id=r.id, title=f"VM '{vm['name']}' can move from {vm['machine_type']} to {target_type}",
            service="Compute Engine", resource=vm["name"], project_id=vm["project"], effort=r.effort,
            monthly_cost=cost, monthly_savings=cost * (1 - ratio),
            evidence={
                "machine_type": vm["machine_type"], "recommended_machine_type": target_type,
                "avg_cpu_utilization_pct": _pct(vm["avg_cpu_utilization"]),
                "p95_cpu_utilization_pct": _pct(vm["p95_cpu_utilization"]),
                "avg_memory_utilization_pct": _pct(vm["avg_memory_utilization"]),
            },
            recommendation=f"Resize to {target_type} during a maintenance window (stop -> set-machine-type -> start).",
            remediation_steps=[
                "Schedule a 15-minute maintenance window with the owning team.",
                f"gcloud compute instances set-machine-type {vm['name']} --machine-type={target_type} --zone={vm['zone']}",
                "Monitor CPU/memory for 7 days; revert if p95 CPU exceeds 80%.",
            ],
        ))
    return out


# --------------------------------------------------------------------------- #
# Persistent Disk
# --------------------------------------------------------------------------- #

UNATTACHED_MIN_DAYS = 30


@rule("pd_unattached_disk", "PD-UNATT", "Unattached persistent disk", "Persistent Disk", "low",
      f"disk has no attached users for >= {UNATTACHED_MIN_DAYS} days")
def pd_unattached(ctx: RuleContext, r: Rule) -> list[Finding]:
    out = []
    for d in ctx.inventory["persistent_disks"]:
        if d["users"] or d["days_since_last_attach"] < UNATTACHED_MIN_DAYS:
            continue
        cost = ctx.billing.resource_cost(d["resource_name"])
        out.append(Finding(
            id="", rule_id=r.id, title=f"Unattached {d['type']} disk '{d['name']}' ({d['size_gib']} GiB)",
            service=PD, resource=d["name"], project_id=d["project"], effort=r.effort,
            monthly_cost=cost, monthly_savings=cost,
            evidence={"disk_type": d["type"], "size_gib": d["size_gib"], "days_unattached": d["days_since_last_attach"],
                      "attached_users": 0},
            recommendation="Take a final snapshot (cheaper archive storage) and delete the disk.",
            remediation_steps=[
                f"gcloud compute snapshots create final-{d['name']} --source-disk={d['name']} --storage-location=us",
                f"gcloud compute disks delete {d['name']} --zone=us-central1-a",
            ],
        ))
    return out


SNAPSHOT_MAX_AGE_DAYS = 90
SNAPSHOT_INCREMENTAL_FACTOR = 0.70  # snapshots are incremental: deleting old ones frees ~70% of their bytes


@rule("pd_old_snapshots", "PD-SNAP", "Old snapshots without a retention policy", "Persistent Disk", "low",
      f"snapshots older than {SNAPSHOT_MAX_AGE_DAYS} days with no snapshot schedule, grouped by source disk")
def pd_snapshots(ctx: RuleContext, r: Rule) -> list[Finding]:
    groups: dict[str, list[dict]] = {}
    for s in ctx.inventory["snapshots"]:
        groups.setdefault(s["source_disk"], []).append(s)
    out = []
    for source, snaps in sorted(groups.items()):
        old = [s for s in snaps if s["age_days"] > SNAPSHOT_MAX_AGE_DAYS and not s["snapshot_schedule"]]
        if not old:
            continue
        total_cost = ctx.billing.resources_cost(s["resource_name"] for s in snaps)
        old_cost = ctx.billing.resources_cost(s["resource_name"] for s in old)
        out.append(Finding(
            id="", rule_id=r.id, title=f"{len(old)} snapshots of '{source}' older than {SNAPSHOT_MAX_AGE_DAYS} days",
            service=PD, resource=f"snapshots/{source}", project_id="demo-data-platform", effort=r.effort,
            monthly_cost=total_cost, monthly_savings=old_cost * SNAPSHOT_INCREMENTAL_FACTOR, confidence="medium",
            evidence={"snapshot_count": len(snaps), "snapshots_older_than_90d": len(old),
                      "old_snapshot_storage_gib": round(sum(s["storage_gib"] for s in old), 1),
                      "oldest_snapshot_age_days": max(s["age_days"] for s in old), "retention_policy": "none",
                      "incremental_reclaim_factor": SNAPSHOT_INCREMENTAL_FACTOR},
            recommendation="Delete snapshots older than 90 days and attach a snapshot schedule with 14-day retention.",
            remediation_steps=[
                f"gcloud compute resource-policies create snapshot-schedule daily-14d --daily-schedule --start-time=03:00 --max-retention-days=14 --region=us-central1",
                f"Attach the schedule to '{source}' (if still in use) and delete snapshots older than 90 days.",
            ],
        ))
    return out


# --------------------------------------------------------------------------- #
# Cloud SQL
# --------------------------------------------------------------------------- #

@rule("cloudsql_rightsizing", "SQL-SIZE", "Over-provisioned Cloud SQL instance", "Cloud SQL", "medium",
      "avg CPU < 30% AND p95 CPU < 50% AND memory < 50%; target vCPU keeps p95 CPU <= 60%, memory >= 1.5x used")
def cloudsql_rightsizing(ctx: RuleContext, r: Rule) -> list[Finding]:
    out = []
    for db in ctx.inventory["cloud_sql_instances"]:
        if not (db["avg_cpu_utilization"] < 0.30 and db["p95_cpu_utilization"] < 0.50 and db["avg_memory_utilization"] < 0.50):
            continue
        tv = max(2, math.ceil(db["vcpus"] * db["p95_cpu_utilization"] / 0.60))
        tv += tv % 2  # custom tiers: even vCPU counts
        if tv >= db["vcpus"]:
            continue
        tm = max(db["memory_gib"] * tv / db["vcpus"], math.ceil(db["memory_gib"] * db["avg_memory_utilization"] * 1.5))
        tm = math.ceil(tm)
        ratio = (tv * P.SQL_VCPU_HOUR + tm * P.SQL_RAM_GIB_HOUR) / (db["vcpus"] * P.SQL_VCPU_HOUR + db["memory_gib"] * P.SQL_RAM_GIB_HOUR)
        compute_cost = ctx.billing.resource_cost(db["resource_name"], ["vCPU", "RAM"])
        cost = ctx.billing.resource_cost(db["resource_name"])
        new_tier = f"db-custom-{tv}-{tm * 1024}"
        out.append(Finding(
            id="", rule_id=r.id, title=f"Cloud SQL '{db['name']}' is oversized ({db['vcpus']} vCPU / {db['memory_gib']} GiB)",
            service="Cloud SQL", resource=db["name"], project_id=db["project"], effort=r.effort,
            monthly_cost=cost, monthly_savings=compute_cost * (1 - ratio),
            evidence={
                "tier": db["tier"], "recommended_tier": new_tier, "high_availability": db["ha"],
                "avg_cpu_utilization_pct": _pct(db["avg_cpu_utilization"]),
                "p95_cpu_utilization_pct": _pct(db["p95_cpu_utilization"]),
                "avg_memory_utilization_pct": _pct(db["avg_memory_utilization"]),
                "avg_connections": db["avg_connections"], "compute_cost_usd": round(compute_cost, 2),
            },
            recommendation=f"Downsize to {new_tier} ({tv} vCPU / {tm} GiB) in the next maintenance window; storage is unchanged.",
            remediation_steps=[
                "Check Query Insights for CPU-heavy queries and confirm connection-pool limits fit the new tier.",
                f"gcloud sql instances patch {db['name']} --tier={new_tier}  (causes a brief restart; schedule off-peak)",
                "Monitor CPU, memory and replication lag for 7 days.",
            ],
        ))
    return out


# --------------------------------------------------------------------------- #
# BigQuery
# --------------------------------------------------------------------------- #

def _tables(ctx: RuleContext) -> dict[str, dict]:
    return {t["resource_name"]: t for t in ctx.inventory["bigquery_tables"]}


PARTITION_HAIRCUT = 0.90


@rule("bigquery_unpartitioned_table", "BQ-PART", "Unpartitioned BigQuery table scanned by date-filtered queries", "BigQuery", "high",
      "recurring workload filters on a date range but the table has no partitioning -> full scans")
def bq_unpartitioned(ctx: RuleContext, r: Rule) -> list[Finding]:
    tables, out = _tables(ctx), []
    for w in ctx.inventory["bigquery_workloads"]:
        t = tables.get(w["table"])
        if not t or t["partitioning"] or not w["date_filter_days"]:
            continue
        cost = ctx.billing.resource_cost(w["resource_name"])
        reduction = (1 - w["date_filter_days"] / t["data_retention_days"]) * PARTITION_HAIRCUT
        savings = cost * reduction
        ctx.bq_query_savings += savings
        ctx.claimed.add(w["resource_name"])
        out.append(Finding(
            id="", rule_id=r.id, title=f"'{t['dataset']}.{t['table']}' is unpartitioned; '{w['workload']}' scans it in full",
            service="BigQuery", resource=f"{t['dataset']}.{t['table']}", project_id=t["project"], effort=r.effort,
            monthly_cost=cost, monthly_savings=savings,
            evidence={
                "table_size_tib": t["size_tib"], "partitioning": "none", "runs_per_month": w["runs_per_day"] * 30,
                "tib_scanned_per_run": w["avg_tib_per_run"], "query_date_window_days": w["date_filter_days"],
                "table_retention_days": t["data_retention_days"], "estimated_scan_reduction_pct": _pct(reduction),
            },
            recommendation=("Recreate the table partitioned by event date (and clustered on common filters), "
                            "require a partition filter, and point the dashboard at the new table."),
            remediation_steps=[
                f"CREATE TABLE {t['dataset']}.{t['table']}_p PARTITION BY DATE(event_timestamp) CLUSTER BY event_name "
                f"OPTIONS(require_partition_filter=TRUE) AS SELECT * FROM {t['dataset']}.{t['table']};",
                "Dual-write for 48h, validate row counts, then swap the dashboard/view to the partitioned table.",
                "Drop the old table after a 7-day rollback window.",
            ],
        ))
    return out


CLUSTER_HAIRCUT = 0.80


@rule("bigquery_unclustered_filters", "BQ-CLUS", "Partitioned table missing clustering on filter columns", "BigQuery", "medium",
      "workload filters on columns that are not clustered; estimate scan reduction from sampled filter selectivity")
def bq_unclustered(ctx: RuleContext, r: Rule) -> list[Finding]:
    tables, out = _tables(ctx), []
    for w in ctx.inventory["bigquery_workloads"]:
        t = tables.get(w["table"])
        if (not t or not t["partitioning"] or t["clustering"] or not w["filter_columns"]
                or w["est_cluster_selectivity"] is None or w["resource_name"] in ctx.claimed):
            continue
        cost = ctx.billing.resource_cost(w["resource_name"])
        reduction = (1 - w["est_cluster_selectivity"]) * CLUSTER_HAIRCUT
        savings = cost * reduction
        ctx.bq_query_savings += savings
        ctx.claimed.add(w["resource_name"])
        out.append(Finding(
            id="", rule_id=r.id, title=f"Cluster '{t['dataset']}.{t['table']}' on {', '.join(w['filter_columns'])}",
            service="BigQuery", resource=f"{t['dataset']}.{t['table']}", project_id=t["project"], effort=r.effort,
            monthly_cost=cost, monthly_savings=savings, confidence="medium",
            evidence={
                "partitioning": t["partitioning"], "clustering": "none", "filter_columns": ", ".join(w["filter_columns"]),
                "tib_scanned_per_month": round(w["runs_per_day"] * w["avg_tib_per_run"] * 30, 1),
                "sampled_filter_selectivity_pct": _pct(w["est_cluster_selectivity"]),
                "estimated_scan_reduction_pct": _pct(reduction),
            },
            recommendation=f"Add clustering on ({', '.join(w['filter_columns'])}); BigQuery re-clusters new data automatically.",
            remediation_steps=[
                f"bq update --clustering_fields={','.join(w['filter_columns'])} {t['project']}:{t['dataset']}.{t['table']}",
                "Backfill: rewrite recent partitions (CREATE OR REPLACE ... CLUSTER BY) so existing data benefits.",
                "Compare bytes processed for the pipeline before/after in INFORMATION_SCHEMA.JOBS.",
            ],
        ))
    return out


SELECT_STAR_MIN_SHARE = 0.20
SELECT_STAR_HAIRCUT = 0.80


@rule("bigquery_select_star_scans", "BQ-SCAN", "Expensive full-column scans (SELECT *) on on-demand pricing", "BigQuery", "medium",
      f"> {int(SELECT_STAR_MIN_SHARE*100)}% of a workload's bytes come from SELECT * queries reading columns they don't use")
def bq_select_star(ctx: RuleContext, r: Rule) -> list[Finding]:
    out = []
    for w in ctx.inventory["bigquery_workloads"]:
        if w["resource_name"] in ctx.claimed or w["select_star_share"] < SELECT_STAR_MIN_SHARE or w["scheduled"]:
            continue
        cost = ctx.billing.resource_cost(w["resource_name"])
        reduction = w["select_star_share"] * (1 - w["avg_column_fraction_used"]) * SELECT_STAR_HAIRCUT
        savings = cost * reduction
        ctx.bq_query_savings += savings
        ctx.claimed.add(w["resource_name"])
        out.append(Finding(
            id="", rule_id=r.id, title=f"Ad-hoc SELECT * queries drive {_pct(w['select_star_share'])}% of '{w['workload']}' bytes",
            service="BigQuery", resource=w["workload"], project_id="demo-data-platform", effort=r.effort,
            monthly_cost=cost, monthly_savings=savings, confidence="medium",
            evidence={
                "queries_per_month": w["runs_per_day"] * 30,
                "tib_scanned_per_month": round(w["runs_per_day"] * w["avg_tib_per_run"] * 30, 1),
                "select_star_bytes_share_pct": _pct(w["select_star_share"]),
                "avg_column_fraction_used_pct": _pct(w["avg_column_fraction_used"]),
                "estimated_scan_reduction_pct": _pct(reduction),
            },
            recommendation=("Publish curated views with only needed columns, set maximum_bytes_billed defaults, "
                            "and add per-user custom query quotas."),
            remediation_steps=[
                "Share a top-20 list of the most expensive queries (INFORMATION_SCHEMA.JOBS) with analysts.",
                "Create curated views exposing commonly used columns; document preview/LIMIT pitfalls.",
                "Set project-level custom quota (QueryUsagePerUserPerDay) and default maximum_bytes_billed.",
            ],
        ))
    return out


STALE_TABLE_DAYS = 90


@rule("bigquery_stale_tables", "BQ-STALE", "Unread BigQuery tables kept in active storage", "BigQuery", "low",
      f"table not read for >= {STALE_TABLE_DAYS} days but rewritten daily (stays in active storage), plus the job rebuilding it")
def bq_stale(ctx: RuleContext, r: Rule) -> list[Finding]:
    out = []
    for t in ctx.inventory["bigquery_tables"]:
        if t["last_read_days_ago"] < STALE_TABLE_DAYS or t["storage_class"] != "active":
            continue
        storage_cost = ctx.billing.resource_cost(t["resource_name"])
        jobs = [w for w in ctx.inventory["bigquery_workloads"] if w["table"] == t["resource_name"]]
        job_cost = sum(ctx.billing.resource_cost(w["resource_name"]) for w in jobs)
        ctx.bq_query_savings += job_cost
        for w in jobs:
            ctx.claimed.add(w["resource_name"])
        out.append(Finding(
            id="", rule_id=r.id, title=f"'{t['dataset']}.{t['table']}' not read in {t['last_read_days_ago']} days but rebuilt daily",
            service="BigQuery", resource=f"{t['dataset']}.{t['table']}", project_id=t["project"], effort=r.effort,
            monthly_cost=storage_cost + job_cost, monthly_savings=storage_cost + job_cost,
            evidence={
                "size_tib": t["size_tib"], "days_since_last_read": t["last_read_days_ago"], "rewritten_daily": t["rewritten_daily"],
                "storage_cost_usd": round(storage_cost, 2), "rebuild_job_cost_usd": round(job_cost, 2),
                "rebuild_jobs": ", ".join(w["workload"] for w in jobs),
            },
            recommendation="Disable the scheduled rebuild job, then set a 7-day table expiration on the scratch dataset.",
            remediation_steps=[
                "Pause the scheduled query that recreates the table and notify the data team.",
                f"bq update --default_table_expiration 604800 {t['project']}:{t['dataset']}",
                f"bq rm -t {t['project']}:{t['dataset']}.{t['table']}  (after confirming no readers)",
            ],
        ))
    return out


EDITIONS_MIN_SAVINGS_PCT = 0.10


@rule("bigquery_editions_vs_on_demand", "BQ-SLOT", "On-demand BigQuery spend that is cheaper on Editions autoscaling slots", "BigQuery", "high",
      "after other BigQuery fixes, compare residual on-demand cost with Standard edition autoscaling "
      f"(avg slots x hours x ${P.BQ_STANDARD_SLOT_HOUR}/slot-hr x {P.BQ_AUTOSCALE_OVERHEAD} overhead); flag if >= 10% cheaper")
def bq_editions(ctx: RuleContext, r: Rule) -> list[Finding]:
    prof = ctx.inventory["bigquery_reservation_profile"]
    if prof.get("pricing_model") != "on_demand":
        return []
    on_demand = sum(ctx.billing.resource_cost(w["resource_name"]) for w in ctx.inventory["bigquery_workloads"])
    residual = on_demand - ctx.bq_query_savings
    if on_demand <= 0 or residual <= 0:
        return []
    est_slots = prof["avg_slots_used"] * residual / on_demand  # slot usage assumed to scale with remaining scan volume
    editions_cost = est_slots * P.HOURS_PER_MONTH * P.BQ_STANDARD_SLOT_HOUR * P.BQ_AUTOSCALE_OVERHEAD
    savings = residual - editions_cost
    if savings < residual * EDITIONS_MIN_SAVINGS_PCT:
        return []
    return [Finding(
        id="", rule_id=r.id, title="Move remaining on-demand BigQuery workloads to Standard edition autoscaling",
        service="BigQuery", resource="demo-data-platform (US multi-region)", project_id="demo-data-platform", effort=r.effort,
        monthly_cost=residual, monthly_savings=savings, confidence="medium",
        evidence={
            "on_demand_analysis_cost_usd": round(on_demand, 2), "savings_from_other_bq_findings_usd": round(ctx.bq_query_savings, 2),
            "residual_on_demand_cost_usd": round(residual, 2), "current_avg_slots": prof["avg_slots_used"],
            "current_p95_slots": prof["p95_slots_used"], "estimated_avg_slots_after_fixes": round(est_slots, 1),
            "estimated_editions_cost_usd": round(editions_cost, 2),
        },
        recommendation=("After partitioning/clustering fixes land, create a Standard edition reservation with baseline 0 and "
                        "autoscaling max ~200 slots; keep on-demand as a fallback for one billing cycle and compare."),
        remediation_steps=[
            "Use the BigQuery slot estimator on 30 days of post-fix job history to confirm the slot profile.",
            "Create a Standard edition reservation (baseline 0, max 200 slots) and assign the data-platform project.",
            "Compare reservation vs on-demand cost after 2 weeks; revert the assignment if it is not cheaper.",
        ],
    )]


# --------------------------------------------------------------------------- #
# Engine
# --------------------------------------------------------------------------- #

def run_rules(billing: BillingIndex, inventory: dict[str, Any]) -> list[Finding]:
    ctx = RuleContext(billing=billing, inventory=inventory)
    findings: list[Finding] = []
    for r in RULES:
        produced = [f for f in r.fn(ctx, r) if f.monthly_savings > 0]
        for i, f in enumerate(produced, start=1):
            f.id = f"{r.prefix}-{i:03d}"
        findings.extend(produced)
    findings.sort(key=lambda f: f.monthly_savings, reverse=True)
    return findings


def rules_catalog() -> list[dict[str, Any]]:
    return [{"id": r.id, "prefix": r.prefix, "name": r.name, "service": r.service, "effort": r.effort,
             "phase": phase_for(r.effort)["days"], "detects": r.detects} for r in RULES]
