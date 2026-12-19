"""Deterministic synthetic GCP billing-export generator.

Produces two artefacts that mimic what a FinOps audit would pull from a real
environment:

1. ``billing_export.csv`` — daily rows shaped like the BigQuery *standard usage
   cost* billing export (invoice_month, usage_start_time, project, service,
   sku, resource_name, labels, region, usage_amount/unit, cost, credits).
2. ``resource_inventory.json`` — a companion inventory with utilization and
   configuration metadata (what you would gather from Cloud Monitoring, Asset
   Inventory, INFORMATION_SCHEMA.JOBS, etc.).

Everything is SYNTHETIC. The fictional SaaS company spends ~$18K/month and has
deliberately planted waste so the audit rules have something realistic to find.
"""

from __future__ import annotations

import calendar
import csv
import json
import random
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta, timezone
from pathlib import Path
from typing import Any

from . import DISCLAIMER
from . import pricing as P

DEFAULT_SEED = 20261130
START_DATE = date(2026, 9, 1)
END_DATE = date(2026, 11, 30)  # inclusive -> 91 days (Sep, Oct, Nov 2026)
AUDIT_MONTH = "202611"
BILLING_ACCOUNT_ID = "000000-SYNTHETIC-DEMO0"
CURRENCY = "USD"

PROJECTS = {
    "demo-saas-prod": "SaaS Production (synthetic)",
    "demo-saas-staging": "SaaS Staging (synthetic)",
    "demo-data-platform": "Data Platform (synthetic)",
    "demo-shared-infra": "Shared Infrastructure (synthetic)",
}

CSV_COLUMNS = [
    "billing_account_id",
    "invoice_month",
    "usage_start_time",
    "usage_end_time",
    "project_id",
    "project_name",
    "service_description",
    "sku_description",
    "resource_name",
    "location_region",
    "labels",
    "usage_amount",
    "usage_unit",
    "cost",
    "currency",
    "credits",
    "cost_type",
]


@dataclass
class Meter:
    service: str
    sku: str
    unit: str
    price: float
    daily: float  # usage units per day at the end of the window
    growth: bool = False  # follows organic growth curve (traffic/data)
    weekly_dip: float = 0.0  # fractional dip on weekends (traffic-driven meters)
    noise: float = 0.0  # gaussian relative noise
    monthly_storage: bool = False  # `daily` is a size; usage = size / days_in_month
    credit: tuple[str, str, float] | None = None  # (type, name, fraction of cost)


@dataclass
class Resource:
    name: str
    project: str
    region: str
    meters: list[Meter]
    labels: dict[str, str] = field(default_factory=dict)
    active_from: date | None = None


@dataclass
class Dataset:
    rows: list[dict[str, Any]]
    inventory: dict[str, Any]
    meta: dict[str, Any]


# --------------------------------------------------------------------------- #
# Meter helpers
# --------------------------------------------------------------------------- #

def _vm_meters(family: str, vcpus: float, mem_gib: float, *, sud: bool) -> list[Meter]:
    fam = family.upper()
    core, ram = (P.N2_CORE_HOUR, P.N2_RAM_GIB_HOUR) if fam == "N2" else (P.E2_CORE_HOUR, P.E2_RAM_GIB_HOUR)
    credit = ("SUSTAINED_USAGE_DISCOUNT", f"Sustained Usage Discount", P.N2_SUSTAINED_USE_DISCOUNT) if sud else None
    return [
        Meter("Compute Engine", f"{fam} Instance Core running in Americas", "hour", core, vcpus * 24, credit=credit),
        Meter("Compute Engine", f"{fam} Instance Ram running in Americas", "gibibyte hour", ram, mem_gib * 24, credit=credit),
    ]


def _disk_meter(disk_type: str, size_gib: float, growth: bool = False) -> Meter:
    sku, price = {
        "pd-standard": ("Storage PD Capacity", P.PD_STANDARD_GIB_MONTH),
        "pd-balanced": ("Balanced PD Capacity", P.PD_BALANCED_GIB_MONTH),
        "pd-ssd": ("SSD backed PD Capacity", P.PD_SSD_GIB_MONTH),
    }[disk_type]
    return Meter("Compute Engine", sku, "gibibyte month", price, size_gib, monthly_storage=True, growth=growth)


MACHINE_TYPES: dict[str, tuple[str, int, int]] = {
    # name: (family, vcpus, memory GiB)
    "e2-medium": ("E2", 1, 4),
    "e2-standard-2": ("E2", 2, 8),
    "e2-standard-4": ("E2", 4, 16),
    "n2-standard-4": ("N2", 4, 16),
    "n2-standard-8": ("N2", 8, 32),
    "n2-highmem-4": ("N2", 4, 32),
    "n2-highmem-8": ("N2", 8, 64),
}


def vm_hourly_price(machine_type: str) -> float:
    fam, v, m = MACHINE_TYPES[machine_type]
    core, ram = (P.N2_CORE_HOUR, P.N2_RAM_GIB_HOUR) if fam == "N2" else (P.E2_CORE_HOUR, P.E2_RAM_GIB_HOUR)
    return v * core + m * ram


# --------------------------------------------------------------------------- #
# Synthetic environment definition
# --------------------------------------------------------------------------- #

def _build_environment(rng: random.Random) -> tuple[list[Resource], dict[str, Any]]:
    resources: list[Resource] = []
    inv: dict[str, Any] = {
        "cloud_run_services": [],
        "gke_clusters": [],
        "gke_node_pools": [],
        "compute_instances": [],
        "persistent_disks": [],
        "snapshots": [],
        "cloud_sql_instances": [],
        "bigquery_tables": [],
        "bigquery_workloads": [],
        "bigquery_reservation_profile": {},
    }

    def add(res: Resource) -> None:
        resources.append(res)

    # ------------------------------ Cloud Run ------------------------------ #
    cloud_run = [
        # name, project, cpu, mem, min, billing, avg_inst/inst_sec, req/day, cpu%, mem%, env
        dict(name="api-gateway", project="demo-saas-prod", cpu=2, memory_gib=1, min_instances=2, max_instances=40,
             billing_mode="instance", avg_instances=11.0, requests_per_day=3_500_000,
             avg_cpu_utilization=0.58, avg_memory_utilization=0.61, p95_latency_ms=180, env="prod"),
        dict(name="checkout-svc", project="demo-saas-prod", cpu=2, memory_gib=2, min_instances=2, max_instances=30,
             billing_mode="instance", avg_instances=8.0, requests_per_day=1_100_000,
             avg_cpu_utilization=0.52, avg_memory_utilization=0.48, p95_latency_ms=240, env="prod"),
        dict(name="search-indexer", project="demo-saas-prod", cpu=2, memory_gib=4, min_instances=0, max_instances=20,
             billing_mode="request", instance_seconds_per_day=260_000, requests_per_day=260_000,
             avg_cpu_utilization=0.64, avg_memory_utilization=0.57, p95_latency_ms=900, env="prod"),
        dict(name="notifications-worker", project="demo-saas-prod", cpu=1, memory_gib=0.5, min_instances=0, max_instances=10,
             billing_mode="request", instance_seconds_per_day=150_000, requests_per_day=750_000,
             avg_cpu_utilization=0.47, avg_memory_utilization=0.52, p95_latency_ms=120, env="prod"),
        # PLANTED: oversized (4 vCPU / 8 GiB at 7% CPU, 12% memory)
        dict(name="pdf-renderer", project="demo-saas-prod", cpu=4, memory_gib=8, min_instances=1, max_instances=10,
             billing_mode="instance", avg_instances=2.2, requests_per_day=9_000,
             avg_cpu_utilization=0.07, avg_memory_utilization=0.12, p95_latency_ms=1400, env="prod"),
        # PLANTED: idle — 3 always-on min instances serving ~35 requests/day
        dict(name="legacy-webhook-relay", project="demo-saas-prod", cpu=2, memory_gib=4, min_instances=3, max_instances=5,
             billing_mode="instance", avg_instances=3.0, requests_per_day=35,
             avg_cpu_utilization=0.01, avg_memory_utilization=0.09, p95_latency_ms=95, env="prod"),
        # PLANTED: idle staging service with always-on min instances
        dict(name="staging-api", project="demo-saas-staging", cpu=1, memory_gib=2, min_instances=2, max_instances=5,
             billing_mode="instance", avg_instances=2.0, requests_per_day=1_200,
             avg_cpu_utilization=0.02, avg_memory_utilization=0.14, p95_latency_ms=210, env="staging"),
    ]
    for svc in cloud_run:
        name, project = svc["name"], svc["project"]
        traffic_dip = 0.25 if svc["env"] == "prod" and svc["requests_per_day"] > 100_000 else 0.0
        if svc["billing_mode"] == "instance":
            inst = svc["avg_instances"]
            meters = [
                Meter("Cloud Run", "Services CPU (Instance-based billing)", "vCPU-second", P.CR_INST_CPU_VCPU_SEC,
                      inst * svc["cpu"] * P.SECONDS_PER_DAY, growth=traffic_dip > 0, weekly_dip=traffic_dip * 0.5, noise=0.03),
                Meter("Cloud Run", "Services Memory (Instance-based billing)", "gibibyte second", P.CR_INST_MEM_GIB_SEC,
                      inst * svc["memory_gib"] * P.SECONDS_PER_DAY, growth=traffic_dip > 0, weekly_dip=traffic_dip * 0.5, noise=0.03),
            ]
        else:
            isec = svc["instance_seconds_per_day"]
            meters = [
                Meter("Cloud Run", "Services CPU (Request-based billing)", "vCPU-second", P.CR_REQ_CPU_VCPU_SEC,
                      isec * svc["cpu"], growth=True, weekly_dip=0.2, noise=0.05),
                Meter("Cloud Run", "Services Memory (Request-based billing)", "gibibyte second", P.CR_REQ_MEM_GIB_SEC,
                      isec * svc["memory_gib"], growth=True, weekly_dip=0.2, noise=0.05),
            ]
        meters.append(Meter("Cloud Run", "Requests", "requests", P.CR_REQUESTS_PER_MILLION / 1_000_000,
                            svc["requests_per_day"], growth=True, weekly_dip=traffic_dip, noise=0.05))
        add(Resource(name, project, "us-central1", meters, {"env": svc["env"], "team": "platform"}))
        inv["cloud_run_services"].append({**svc, "region": "us-central1", "resource_name": name})

    # -------------------------------- GKE ---------------------------------- #
    clusters = [
        dict(name="prod-gke", project="demo-saas-prod", location="us-central1", mode="standard", env="prod", free_tier=False),
        dict(name="staging-gke", project="demo-saas-staging", location="us-central1-a", mode="standard", env="staging", free_tier=True),
    ]
    for c in clusters:
        credit = ("FREE_TIER", "GKE free tier (one zonal cluster)", 1.0) if c["free_tier"] else None
        add(Resource(f"{c['name']}", c["project"], "us-central1",
                     [Meter("Kubernetes Engine", "Regional Kubernetes Clusters" if c["location"].count("-") == 1 else "Zonal Kubernetes Clusters",
                            "hour", P.GKE_CLUSTER_FEE_HOUR, 24, credit=credit)],
                     {"env": c["env"], "goog-k8s-cluster-name": c["name"]}))
        inv["gke_clusters"].append({**c, "resource_name": c["name"]})

    node_pools = [
        # PLANTED: 8 x n2-standard-8 with ~24% CPU usage and 38% memory requested
        dict(cluster="prod-gke", project="demo-saas-prod", pool="general-pool", machine_type="n2-standard-8", node_count=8,
             autoscaling=False, min_nodes=3, avg_cpu_utilization=0.24, avg_memory_utilization=0.31,
             cpu_requested_pct=0.34, memory_requested_pct=0.38, env="prod", spot=False),
        dict(cluster="prod-gke", project="demo-saas-prod", pool="highmem-pool", machine_type="n2-highmem-4", node_count=5,
             autoscaling=True, min_nodes=3, avg_cpu_utilization=0.58, avg_memory_utilization=0.71,
             cpu_requested_pct=0.68, memory_requested_pct=0.74, env="prod", spot=False),
        # PLANTED: staging pool running 24/7 at ~8% CPU
        dict(cluster="staging-gke", project="demo-saas-staging", pool="default-pool", machine_type="e2-standard-4", node_count=4,
             autoscaling=False, min_nodes=1, avg_cpu_utilization=0.08, avg_memory_utilization=0.14,
             cpu_requested_pct=0.15, memory_requested_pct=0.22, env="staging", spot=False),
    ]
    for np_ in node_pools:
        fam, v, m = MACHINE_TYPES[np_["machine_type"]]
        nodes = []
        for i in range(np_["node_count"]):
            suffix = f"{rng.randrange(16**6):06x}"
            node = f"gke-{np_['cluster']}-{np_['pool']}-{suffix}"
            nodes.append(node)
            labels = {"env": np_["env"], "goog-k8s-cluster-name": np_["cluster"], "goog-k8s-node-pool-name": np_["pool"]}
            add(Resource(node, np_["project"], "us-central1", _vm_meters(fam, v, m, sud=(fam == "N2")), labels))
            add(Resource(f"{node}-boot", np_["project"], "us-central1", [_disk_meter("pd-balanced", 100)], labels))
        inv["gke_node_pools"].append({**np_, "vcpus": v, "memory_gib": m, "nodes": nodes,
                                      "resource_name": f"{np_['cluster']}/{np_['pool']}"})

    # --------------------------- Compute Engine ---------------------------- #
    vms = [
        dict(name="ops-bastion", project="demo-shared-infra", machine_type="e2-medium", avg_cpu_utilization=0.06,
             p95_cpu_utilization=0.22, avg_memory_utilization=0.30, avg_network_mbps=0.8, env="prod", boot_gib=20),
        dict(name="ci-runner-01", project="demo-shared-infra", machine_type="n2-standard-8", avg_cpu_utilization=0.41,
             p95_cpu_utilization=0.93, avg_memory_utilization=0.55, avg_network_mbps=38.0, env="ci", boot_gib=100),
        dict(name="ci-runner-02", project="demo-shared-infra", machine_type="n2-standard-8", avg_cpu_utilization=0.37,
             p95_cpu_utilization=0.91, avg_memory_utilization=0.52, avg_network_mbps=33.0, env="ci", boot_gib=100),
        dict(name="vpn-gateway", project="demo-shared-infra", machine_type="e2-standard-2", avg_cpu_utilization=0.18,
             p95_cpu_utilization=0.44, avg_memory_utilization=0.35, avg_network_mbps=22.0, env="prod", boot_gib=20),
        dict(name="redis-cache-vm", project="demo-saas-prod", machine_type="n2-highmem-4", avg_cpu_utilization=0.35,
             p95_cpu_utilization=0.62, avg_memory_utilization=0.72, avg_network_mbps=64.0, env="prod", boot_gib=50),
        # PLANTED: idle legacy ETL workers (job migrated to Dataflow, VMs left running)
        dict(name="legacy-etl-worker-01", project="demo-data-platform", machine_type="n2-standard-8", avg_cpu_utilization=0.011,
             p95_cpu_utilization=0.035, avg_memory_utilization=0.08, avg_network_mbps=0.04, env="prod", boot_gib=100),
        dict(name="legacy-etl-worker-02", project="demo-data-platform", machine_type="n2-standard-8", avg_cpu_utilization=0.014,
             p95_cpu_utilization=0.041, avg_memory_utilization=0.07, avg_network_mbps=0.05, env="prod", boot_gib=100),
        # PLANTED: over-provisioned reporting VM
        dict(name="reporting-vm", project="demo-data-platform", machine_type="n2-highmem-8", avg_cpu_utilization=0.09,
             p95_cpu_utilization=0.26, avg_memory_utilization=0.18, avg_network_mbps=6.5, env="prod", boot_gib=100),
    ]
    for vm in vms:
        fam, v, m = MACHINE_TYPES[vm["machine_type"]]
        labels = {"env": vm["env"], "team": "data" if vm["project"] == "demo-data-platform" else "platform"}
        add(Resource(vm["name"], vm["project"], "us-central1", _vm_meters(fam, v, m, sud=(fam == "N2")), labels))
        add(Resource(f"{vm['name']}-boot", vm["project"], "us-central1", [_disk_meter("pd-balanced", vm["boot_gib"])], labels))
        inv["compute_instances"].append({**vm, "vcpus": v, "memory_gib": m, "status": "RUNNING",
                                         "zone": "us-central1-a", "resource_name": vm["name"]})
        inv["persistent_disks"].append(dict(name=f"{vm['name']}-boot", project=vm["project"], type="pd-balanced",
                                            size_gib=vm["boot_gib"], users=[vm["name"]], status="READY",
                                            days_since_last_attach=0, resource_name=f"{vm['name']}-boot"))

    # ---------------------------- Persistent Disk -------------------------- #
    disks = [
        dict(name="reporting-vm-data", project="demo-data-platform", type="pd-ssd", size_gib=2048, users=["reporting-vm"], days_since_last_attach=0),
        dict(name="ci-runner-cache", project="demo-shared-infra", type="pd-ssd", size_gib=500, users=["ci-runner-01"], days_since_last_attach=0),
        # PLANTED: unattached disks
        dict(name="etl-scratch-disk-01", project="demo-data-platform", type="pd-ssd", size_gib=1000, users=[], days_since_last_attach=74),
        dict(name="etl-scratch-disk-02", project="demo-data-platform", type="pd-ssd", size_gib=1000, users=[], days_since_last_attach=74),
        dict(name="old-jenkins-home", project="demo-shared-infra", type="pd-balanced", size_gib=500, users=[], days_since_last_attach=212),
        dict(name="migration-temp-disk", project="demo-saas-prod", type="pd-standard", size_gib=2000, users=[], days_since_last_attach=131),
        dict(name="pvc-3f9a1c2e-orphaned", project="demo-saas-prod", type="pd-balanced", size_gib=200, users=[], days_since_last_attach=45),
    ]
    for d in disks:
        add(Resource(d["name"], d["project"], "us-central1", [_disk_meter(d["type"], d["size_gib"])], {"env": "prod"}))
        inv["persistent_disks"].append({**d, "status": "READY", "resource_name": d["name"]})

    # PLANTED: snapshot sprawl — manual snapshots with no retention policy
    snapshot_sources = [("reporting-vm-data", 30, 205), ("legacy-etl-worker-01-boot", 9, 160), ("old-jenkins-home", 7, 240)]
    for source, count, max_age in snapshot_sources:
        for i in range(count):
            age = int(max_age - i * (max_age - 3) / max(count - 1, 1))
            created = END_DATE - timedelta(days=age)
            size = round(rng.uniform(150, 320) if source == "reporting-vm-data" else rng.uniform(40, 120), 1)
            sname = f"snap-{source}-{created:%Y%m%d}"
            add(Resource(sname, "demo-data-platform" if source != "old-jenkins-home" else "demo-shared-infra", "us",
                         [Meter("Compute Engine", "Storage PD Snapshot", "gibibyte month", P.SNAPSHOT_GIB_MONTH, size, monthly_storage=True)],
                         {"source-disk": source}, active_from=max(created, START_DATE) if created > START_DATE else None))
            inv["snapshots"].append(dict(name=sname, source_disk=source, storage_gib=size, created=created.isoformat(),
                                         age_days=age, snapshot_schedule=None, resource_name=sname))

    # ------------------------------ Cloud SQL ------------------------------ #
    sql = [
        # PLANTED: oversized primary — 16 vCPU / 60 GiB HA at 11% avg, 27% p95 CPU
        dict(name="prod-pg-main", project="demo-saas-prod", engine="POSTGRES_15", tier="db-custom-16-61440", vcpus=16, memory_gib=60,
             ha=True, storage_gib=1500, avg_cpu_utilization=0.11, p95_cpu_utilization=0.27, avg_memory_utilization=0.31,
             avg_connections=140, env="prod"),
        # PLANTED: oversized analytics read replica
        dict(name="prod-pg-replica-analytics", project="demo-saas-prod", engine="POSTGRES_15", tier="db-custom-8-30720", vcpus=8,
             memory_gib=30, ha=False, storage_gib=900, avg_cpu_utilization=0.05, p95_cpu_utilization=0.12,
             avg_memory_utilization=0.19, avg_connections=3, env="prod"),
        # near-miss: low average but spiky p95 -> should NOT be flagged
        dict(name="staging-mysql", project="demo-saas-staging", engine="MYSQL_8_0", tier="db-custom-4-15360", vcpus=4, memory_gib=15,
             ha=False, storage_gib=150, avg_cpu_utilization=0.14, p95_cpu_utilization=0.63, avg_memory_utilization=0.46,
             avg_connections=22, env="staging"),
    ]
    for db in sql:
        mult = 2 if db["ha"] else 1
        ha_tag = "Regional - " if db["ha"] else "Zonal - "
        meters = [
            Meter("Cloud SQL", f"Cloud SQL for {db['engine'].split('_')[0].title()}: {ha_tag}vCPU in Americas", "hour",
                  P.SQL_VCPU_HOUR * mult, db["vcpus"] * 24),
            Meter("Cloud SQL", f"Cloud SQL for {db['engine'].split('_')[0].title()}: {ha_tag}RAM in Americas", "gibibyte hour",
                  P.SQL_RAM_GIB_HOUR * mult, db["memory_gib"] * 24),
            Meter("Cloud SQL", f"Cloud SQL for {db['engine'].split('_')[0].title()}: {ha_tag}Standard storage in Americas", "gibibyte month",
                  P.SQL_SSD_GIB_MONTH * mult, db["storage_gib"], monthly_storage=True, growth=True),
        ]
        add(Resource(db["name"], db["project"], "us-central1", meters, {"env": db["env"], "team": "platform"}))
        inv["cloud_sql_instances"].append({**db, "region": "us-central1", "resource_name": db["name"]})

    # ------------------------------ BigQuery ------------------------------- #
    tables = [
        # PLANTED: large unpartitioned events table queried for "last 7 days"
        dict(dataset="analytics", table="events_raw", size_tib=1.30, storage_class="active", partitioning=None,
             clustering=[], data_retention_days=400, last_read_days_ago=0, rewritten_daily=False),
        # PLANTED: partitioned but unclustered sessions table filtered by tier/country
        dict(dataset="analytics", table="sessions", size_tib=4.2, storage_class="active", partitioning="session_date",
             clustering=[], data_retention_days=730, last_read_days_ago=0, rewritten_daily=False),
        dict(dataset="analytics", table="events_archive", size_tib=14.0, storage_class="long_term", partitioning="event_date",
             clustering=["customer_id"], data_retention_days=1825, last_read_days_ago=41, rewritten_daily=False),
        dict(dataset="raw_ingest", table="clickstream_landing", size_tib=9.0, storage_class="active", partitioning="_PARTITIONTIME",
             clustering=["event_name"], data_retention_days=120, last_read_days_ago=0, rewritten_daily=False),
        dict(dataset="billing", table="invoices_hist", size_tib=0.4, storage_class="active", partitioning="invoice_date",
             clustering=["account_id"], data_retention_days=2555, last_read_days_ago=0, rewritten_daily=False),
        # PLANTED: abandoned scratch tables re-created daily (stay "active"), never read
        dict(dataset="scratch", table="tmp_user_snapshots", size_tib=6.5, storage_class="active", partitioning=None,
             clustering=[], data_retention_days=1, last_read_days_ago=187, rewritten_daily=True),
    ]
    for t in tables:
        fq = f"demo-data-platform.{t['dataset']}.{t['table']}"
        active = t["storage_class"] == "active"
        sku = "Active Logical Storage" if active else "Long Term Logical Storage"
        price = P.BQ_ACTIVE_STORAGE_GIB_MONTH if active else P.BQ_LONG_TERM_STORAGE_GIB_MONTH
        add(Resource(fq, "demo-data-platform", "us",
                     [Meter("BigQuery", sku, "gibibyte month", price, t["size_tib"] * 1024, monthly_storage=True, growth=True)],
                     {"dataset": t["dataset"]}))
        inv["bigquery_tables"].append({**t, "project": "demo-data-platform", "resource_name": fq})

    workloads = [
        dict(workload="looker_dashboard_refresh", table="demo-data-platform.analytics.events_raw", runs_per_day=4,
             avg_tib_per_run=1.30, date_filter_days=7, filter_columns=["event_date"], select_star_share=0.0,
             avg_column_fraction_used=0.9, est_cluster_selectivity=None, scheduled=True),
        dict(workload="ml_feature_pipeline", table="demo-data-platform.analytics.sessions", runs_per_day=1,
             avg_tib_per_run=1.10, date_filter_days=90, filter_columns=["customer_tier", "country"], select_star_share=0.0,
             avg_column_fraction_used=0.8, est_cluster_selectivity=0.35, scheduled=True),
        dict(workload="finance_revenue_rollup", table="demo-data-platform.billing.invoices_hist", runs_per_day=1,
             avg_tib_per_run=0.05, date_filter_days=35, filter_columns=["account_id"], select_star_share=0.0,
             avg_column_fraction_used=0.7, est_cluster_selectivity=None, scheduled=True),
        # PLANTED: ad-hoc analyst queries with heavy SELECT * usage
        dict(workload="adhoc_analyst_queries", table="demo-data-platform.raw_ingest.clickstream_landing", runs_per_day=190,
             avg_tib_per_run=0.05, date_filter_days=None, filter_columns=[], select_star_share=0.38,
             avg_column_fraction_used=0.25, est_cluster_selectivity=None, scheduled=False),
        # PLANTED: abandoned job rebuilding scratch tables nobody reads
        dict(workload="scratch_snapshot_rebuild", table="demo-data-platform.scratch.tmp_user_snapshots", runs_per_day=1,
             avg_tib_per_run=0.40, date_filter_days=None, filter_columns=[], select_star_share=1.0,
             avg_column_fraction_used=1.0, est_cluster_selectivity=None, scheduled=True),
    ]
    for w in workloads:
        rname = f"bigquery-jobs/{w['workload']}"
        add(Resource(rname, "demo-data-platform", "us",
                     [Meter("BigQuery", "Analysis", "tebibyte", P.BQ_ON_DEMAND_TIB, w["runs_per_day"] * w["avg_tib_per_run"],
                            growth=w["workload"] != "scratch_snapshot_rebuild",
                            weekly_dip=0.6 if not w["scheduled"] else 0.0, noise=0.08 if not w["scheduled"] else 0.02)],
                     {"bq_workload": w["workload"]}))
        inv["bigquery_workloads"].append({**w, "pricing_model": "on_demand", "resource_name": rname})
    inv["bigquery_reservation_profile"] = dict(
        pricing_model="on_demand", avg_slots_used=52, p95_slots_used=410, edition_candidate="STANDARD",
        note="Slot usage derived from INFORMATION_SCHEMA.JOBS total_slot_ms over the audit month (synthetic).",
    )

    # --------------------- Background: Cloud Storage ----------------------- #
    for bucket, gib, cls in [("demo-prod-user-uploads", 26_000, "standard"), ("demo-data-lake-raw", 40_000, "standard"),
                             ("demo-db-backups", 12_000, "nearline"), ("demo-build-artifacts", 2_600, "standard")]:
        price = P.GCS_STANDARD_GIB_MONTH if cls == "standard" else P.GCS_NEARLINE_GIB_MONTH
        sku = "Standard Storage US Multi-region" if cls == "standard" else "Nearline Storage US Multi-region"
        add(Resource(bucket, "demo-saas-prod" if "prod" in bucket or "db" in bucket else "demo-data-platform", "us",
                     [Meter("Cloud Storage", sku, "gibibyte month", price, gib, monthly_storage=True, growth=True)],
                     {"storage-class": cls}))

    # ----------------------- Background: Networking ------------------------ #
    add(Resource("egress-internet", "demo-saas-prod", "us-central1",
                 [Meter("Networking", "Network Internet Data Transfer Out from Americas", "gibibyte", P.EGRESS_INTERNET_GIB,
                        7_000 / 30, growth=True, weekly_dip=0.2, noise=0.06)], {"env": "prod"}))
    add(Resource("inter-zone-traffic", "demo-saas-prod", "us-central1",
                 [Meter("Networking", "Network Inter Zone Data Transfer Out", "gibibyte", P.EGRESS_INTER_ZONE_GIB,
                        17_000 / 30, growth=True, noise=0.05)], {"env": "prod"}))
    add(Resource("prod-cloud-nat", "demo-saas-prod", "us-central1",
                 [Meter("Networking", "Cloud NAT Gateway Uptime", "hour", P.NAT_GATEWAY_HOUR, 24),
                  Meter("Networking", "Cloud NAT Data Processing", "gibibyte", P.NAT_DATA_GIB, 1_500 / 30, growth=True, noise=0.05)],
                 {"env": "prod"}))
    add(Resource("prod-https-lb", "demo-saas-prod", "global",
                 [Meter("Networking", "Global External Application Load Balancer Forwarding Rule", "hour",
                        P.LB_FORWARDING_RULE_HOUR, 24 * 3)], {"env": "prod"}))

    return resources, inv


# --------------------------------------------------------------------------- #
# Row generation
# --------------------------------------------------------------------------- #

def _days() -> list[date]:
    n = (END_DATE - START_DATE).days + 1
    return [START_DATE + timedelta(days=i) for i in range(n)]


def generate(seed: int = DEFAULT_SEED) -> Dataset:
    """Generate the full synthetic dataset deterministically from ``seed``."""
    rng = random.Random(seed)
    resources, inventory = _build_environment(rng)
    days = _days()
    n = len(days)
    rows: list[dict[str, Any]] = []
    for idx, day in enumerate(days):
        growth = 0.93 + 0.07 * (idx / (n - 1))  # ~7% organic growth across the window
        dim = calendar.monthrange(day.year, day.month)[1]
        weekend = day.weekday() >= 5
        start = datetime(day.year, day.month, day.day, tzinfo=timezone.utc)
        for res in resources:
            if res.active_from and day < res.active_from:
                continue
            for m in res.meters:
                usage = m.daily / dim if m.monthly_storage else m.daily
                if m.growth:
                    usage *= growth
                if weekend and m.weekly_dip:
                    usage *= 1 - m.weekly_dip
                if m.noise:
                    usage *= max(0.5, rng.gauss(1.0, m.noise))
                cost = round(usage * m.price, 6)
                credits = []
                if m.credit:
                    ctype, cname, frac = m.credit
                    credits.append({"name": cname, "type": ctype, "amount": round(-cost * frac, 6)})
                rows.append({
                    "billing_account_id": BILLING_ACCOUNT_ID,
                    "invoice_month": f"{day:%Y%m}",
                    "usage_start_time": start.isoformat(),
                    "usage_end_time": (start + timedelta(days=1)).isoformat(),
                    "project_id": res.project,
                    "project_name": PROJECTS[res.project],
                    "service_description": m.service,
                    "sku_description": m.sku,
                    "resource_name": res.name,
                    "location_region": res.region,
                    "labels": dict(res.labels),
                    "usage_amount": round(usage, 6),
                    "usage_unit": m.unit,
                    "cost": cost,
                    "currency": CURRENCY,
                    "credits": credits,
                    "cost_type": "regular",
                })
    meta = {
        "synthetic": True,
        "disclaimer": DISCLAIMER,
        "seed": seed,
        "billing_account_id": BILLING_ACCOUNT_ID,
        "window_start": START_DATE.isoformat(),
        "window_end": END_DATE.isoformat(),
        "audit_month": AUDIT_MONTH,
        "currency": CURRENCY,
        "row_count": len(rows),
        "resource_count": len(resources),
        "projects": PROJECTS,
        "pricing_note": "Costs use illustrative us-central1 list prices (see pricing.py); verify against official GCP pricing.",
    }
    inventory["_synthetic_notice"] = DISCLAIMER
    return Dataset(rows=rows, inventory=inventory, meta=meta)


# --------------------------------------------------------------------------- #
# Persistence
# --------------------------------------------------------------------------- #

def write_dataset(ds: Dataset, out_dir: str | Path) -> dict[str, Path]:
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    billing = out / "billing_export.csv"
    with billing.open("w", newline="") as fh:
        w = csv.DictWriter(fh, fieldnames=CSV_COLUMNS)
        w.writeheader()
        for r in ds.rows:
            w.writerow({**r, "labels": json.dumps(r["labels"], sort_keys=True), "credits": json.dumps(r["credits"])})
    inv = out / "resource_inventory.json"
    inv.write_text(json.dumps(ds.inventory, indent=2))
    meta = out / "metadata.json"
    meta.write_text(json.dumps(ds.meta, indent=2))
    return {"billing": billing, "inventory": inv, "metadata": meta}


def load_dataset(data_dir: str | Path) -> Dataset:
    d = Path(data_dir)
    rows: list[dict[str, Any]] = []
    with (d / "billing_export.csv").open(newline="") as fh:
        for r in csv.DictReader(fh):
            r["labels"] = json.loads(r["labels"])
            r["credits"] = json.loads(r["credits"])
            r["usage_amount"] = float(r["usage_amount"])
            r["cost"] = float(r["cost"])
            rows.append(r)
    inventory = json.loads((d / "resource_inventory.json").read_text())
    meta = json.loads((d / "metadata.json").read_text())
    return Dataset(rows=rows, inventory=inventory, meta=meta)
