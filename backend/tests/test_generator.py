import json

from gcp_finops_audit.billing import BillingIndex, service_category
from gcp_finops_audit.generator import CSV_COLUMNS, generate, load_dataset, write_dataset


def test_generator_is_deterministic():
    a, b = generate(seed=7), generate(seed=7)
    assert a.rows == b.rows
    assert a.inventory == b.inventory


def test_different_seed_changes_noise_but_not_shape():
    a, b = generate(seed=1), generate(seed=2)
    assert len(a.rows) == len(b.rows)
    assert a.rows != b.rows


def test_total_monthly_spend_is_about_18k(dataset):
    b = BillingIndex(dataset.rows, dataset.meta["audit_month"])
    assert 17_000 <= b.total_monthly <= 19_000
    for month, by_svc in b.monthly.items():
        assert 16_500 <= sum(by_svc.values()) <= 19_500, month


def test_rows_look_like_billing_export(dataset):
    row = dataset.rows[0]
    assert set(CSV_COLUMNS) <= set(row)
    assert row["invoice_month"].isdigit() and len(row["invoice_month"]) == 6
    days = {r["usage_start_time"][:10] for r in dataset.rows}
    assert 30 <= len(days) <= 92


def test_required_services_present(dataset):
    cats = {service_category(r) for r in dataset.rows}
    for svc in ["Cloud Run", "Kubernetes Engine (GKE)", "BigQuery", "Cloud SQL", "Compute Engine", "Persistent Disk"]:
        assert svc in cats


def test_gke_nodes_billed_as_compute_engine_but_categorised_as_gke(dataset):
    node_rows = [r for r in dataset.rows if "goog-k8s-node-pool-name" in r["labels"]]
    assert node_rows
    assert all(r["service_description"] == "Compute Engine" for r in node_rows)
    assert all(service_category(r) == "Kubernetes Engine (GKE)" for r in node_rows)


def test_dataset_marked_synthetic(dataset):
    assert dataset.meta["synthetic"] is True
    assert "SYNTHETIC" in dataset.meta["disclaimer"]
    assert all(p.startswith("demo-") for p in dataset.meta["projects"])


def test_write_and_load_roundtrip(tmp_path, dataset):
    write_dataset(dataset, tmp_path)
    loaded = load_dataset(tmp_path)
    assert len(loaded.rows) == len(dataset.rows)
    assert abs(sum(r["cost"] for r in loaded.rows) - sum(r["cost"] for r in dataset.rows)) < 0.01
    assert json.loads((tmp_path / "metadata.json").read_text())["synthetic"] is True
