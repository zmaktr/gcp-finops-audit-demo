import pytest

from gcp_finops_audit.rules import PHASES, RULES, severity_for


def by_rule(findings, rule_id):
    return [f for f in findings if f["rule_id"] == rule_id]


def resources(findings, rule_id):
    return {f["resource"] for f in by_rule(findings, rule_id)}


def test_every_rule_fires(findings):
    fired = {f["rule_id"] for f in findings}
    assert fired == {r.id for r in RULES}


def test_idle_cloud_run(findings):
    assert resources(findings, "cloud_run_idle_min_instances") == {"legacy-webhook-relay", "staging-api"}


def test_cloud_run_rightsizing(findings):
    assert resources(findings, "cloud_run_rightsizing") == {"pdf-renderer"}
    f = by_rule(findings, "cloud_run_rightsizing")[0]
    assert f["evidence"]["recommended_vcpu"] < f["evidence"]["current_vcpu"]


def test_gke_overprovisioned_pools(findings):
    assert resources(findings, "gke_node_pool_rightsizing") == {"prod-gke/general-pool", "staging-gke/default-pool"}
    prod = next(f for f in by_rule(findings, "gke_node_pool_rightsizing") if f["resource"] == "prod-gke/general-pool")
    assert prod["evidence"]["recommended_node_count"] < prod["evidence"]["node_count"]


def test_idle_and_oversized_vms(findings):
    assert resources(findings, "compute_idle_vm") == {"legacy-etl-worker-01", "legacy-etl-worker-02"}
    assert resources(findings, "compute_vm_rightsizing") == {"reporting-vm"}


def test_unattached_disks(findings):
    assert resources(findings, "pd_unattached_disk") == {
        "etl-scratch-disk-01", "etl-scratch-disk-02", "old-jenkins-home", "migration-temp-disk", "pvc-3f9a1c2e-orphaned"}
    for f in by_rule(findings, "pd_unattached_disk"):
        assert f["monthly_savings"] == f["monthly_cost"]


def test_old_snapshots(findings):
    snaps = by_rule(findings, "pd_old_snapshots")
    assert snaps and all(f["evidence"]["snapshots_older_than_90d"] > 0 for f in snaps)


def test_cloudsql_rightsizing_skips_spiky_instance(findings):
    assert resources(findings, "cloudsql_rightsizing") == {"prod-pg-main", "prod-pg-replica-analytics"}


def test_bigquery_rules(findings):
    assert resources(findings, "bigquery_unpartitioned_table") == {"analytics.events_raw"}
    assert resources(findings, "bigquery_unclustered_filters") == {"analytics.sessions"}
    assert resources(findings, "bigquery_select_star_scans") == {"adhoc_analyst_queries"}
    assert resources(findings, "bigquery_stale_tables") == {"scratch.tmp_user_snapshots"}
    slot = by_rule(findings, "bigquery_editions_vs_on_demand")
    assert len(slot) == 1
    ev = slot[0]["evidence"]
    # editions savings must be computed on residual spend, not double-count other BigQuery fixes
    assert ev["residual_on_demand_cost_usd"] == pytest.approx(
        ev["on_demand_analysis_cost_usd"] - ev["savings_from_other_bq_findings_usd"], abs=0.02)


def test_healthy_resources_not_flagged(findings):
    flagged = {f["resource"] for f in findings}
    for healthy in ["api-gateway", "checkout-svc", "prod-gke/highmem-pool", "staging-mysql", "ci-runner-01", "redis-cache-vm"]:
        assert healthy not in flagged


def test_finding_shape_and_savings_math(findings):
    required = {"id", "title", "service", "resource", "severity", "effort", "monthly_savings", "annual_savings",
                "evidence", "recommendation", "remediation_steps", "phase"}
    ids = set()
    for f in findings:
        assert required <= set(f)
        assert f["annual_savings"] == pytest.approx(12 * f["monthly_savings"], abs=0.001)
        assert 0 < f["monthly_savings"] <= f["monthly_cost"] + 1e-9
        assert f["severity"] in {"high", "medium", "low"} and f["effort"] in {"low", "medium", "high"}
        assert f["evidence"] and f["remediation_steps"]
        assert f["id"] not in ids
        ids.add(f["id"])


def test_severity_thresholds():
    assert severity_for(500) == "high"
    assert severity_for(499.99) == "medium"
    assert severity_for(150) == "medium"
    assert severity_for(10) == "low"


def test_14_day_plan_assignment(findings, audit):
    phase_by_effort = {"low": "Days 1-3", "medium": "Days 4-7", "high": "Days 8-14"}
    for f in findings:
        assert f["phase"]["days"] == phase_by_effort[f["effort"]]
    plan = audit["plan"]
    assert [p["days"] for p in plan] == ["Days 1-3", "Days 4-7", "Days 8-14"]
    assert plan[-1]["end_day"] == 14 and [p["id"] for p in plan] == [p["id"] for p in PHASES]
    planned = [fid for p in plan for fid in p["finding_ids"]]
    assert sorted(planned) == sorted(f["id"] for f in findings)
    assert all(p["finding_ids"] for p in plan)
