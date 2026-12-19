import pytest

from gcp_finops_audit.report import render_report_html


def test_summary_math(audit):
    s, f = audit["summary"], audit["findings"]
    assert 17_000 <= s["total_monthly_spend"] <= 19_000
    assert s["total_monthly_savings"] == pytest.approx(sum(x["monthly_savings"] for x in f), abs=0.05)
    assert s["total_annual_savings"] == pytest.approx(12 * s["total_monthly_savings"], abs=0.05)
    assert s["savings_pct"] == pytest.approx(100 * s["total_monthly_savings"] / s["total_monthly_spend"], abs=0.05)
    assert sum(s["findings_by_severity"].values()) == len(f) == s["findings_count"]


def test_services_reconcile(audit):
    svc = audit["services"]
    assert sum(x["monthly_spend"] for x in svc) == pytest.approx(audit["summary"]["total_monthly_spend"], abs=0.1)
    assert sum(x["monthly_savings"] for x in svc) == pytest.approx(audit["summary"]["total_monthly_savings"], abs=0.1)


def test_timeseries(audit):
    ts = audit["timeseries"]
    assert len(ts["daily"]) == 91 and len(ts["monthly"]) == 3
    assert ts["monthly"][-1]["total"] == pytest.approx(audit["summary"]["total_monthly_spend"], abs=0.1)


def test_report_html_contains_disclaimer_and_sections(audit):
    html = render_report_html(audit)
    assert html.count("SYNTHETIC REFERENCE DEMO") >= 2  # top banner + footer
    assert "not a real client" in html and '<div class="disclaimer">' in html
    for needle in ["Executive summary", "14-day remediation plan", "Days 1-3", "Days 8-14", "@media print", "<svg"]:
        assert needle in html
    for f in audit["findings"]:
        assert f["id"] in html
    assert "http://" not in html.replace("http://www.w3.org", "") and "<script" not in html


# ----------------------------- API ------------------------------------------ #

def test_health(client):
    r = client.get("/api/health")
    assert r.status_code == 200 and r.json()["status"] == "ok" and r.json()["synthetic"] is True


def test_summary_endpoint(client, audit):
    body = client.get("/api/summary").json()
    assert body["summary"]["total_monthly_spend"] == audit["summary"]["total_monthly_spend"]
    assert body["meta"]["synthetic"] is True


def test_services_endpoint(client):
    body = client.get("/api/services").json()
    assert {"Cloud Run", "BigQuery", "Cloud SQL"} <= {s["service"] for s in body}


def test_findings_filters(client, findings):
    assert client.get("/api/findings").json()["count"] == len(findings)
    cr = client.get("/api/findings", params={"service": "Cloud Run"}).json()
    assert cr["count"] > 0 and all(f["service"] == "Cloud Run" for f in cr["findings"])
    hi = client.get("/api/findings", params={"severity": "high"}).json()
    assert all(f["severity"] == "high" for f in hi["findings"])
    low = client.get("/api/findings", params={"effort": "low", "sort": "severity"}).json()
    assert all(f["effort"] == "low" for f in low["findings"])
    assert client.get("/api/findings", params={"severity": "bogus"}).status_code == 422


def test_finding_detail(client, findings):
    fid = findings[0]["id"]
    assert client.get(f"/api/findings/{fid}").json()["id"] == fid
    assert client.get("/api/findings/NOPE-999").status_code == 404


def test_timeseries_endpoint(client):
    assert len(client.get("/api/timeseries", params={"granularity": "monthly"}).json()["monthly"]) == 3
    body = client.get("/api/timeseries").json()
    assert "daily" in body and "monthly" in body


def test_report_endpoints(client):
    r = client.get("/api/report.html")
    assert r.status_code == 200 and r.headers["content-type"].startswith("text/html")
    assert "SYNTHETIC REFERENCE DEMO" in r.text and "not a real client" in r.text
    d = client.get("/api/report.html", params={"download": True})
    assert "attachment" in d.headers["content-disposition"]
    j = client.get("/api/report.json").json()
    assert {"meta", "summary", "services", "findings", "plan", "timeseries"} <= set(j)


def test_cors_for_vite(client):
    r = client.get("/api/health", headers={"Origin": "http://localhost:5173"})
    assert r.headers.get("access-control-allow-origin") == "http://localhost:5173"
