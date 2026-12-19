import json

from gcp_finops_audit.cli import main


def test_cli_generate_and_audit(tmp_path, capsys):
    data, out, snap = tmp_path / "data", tmp_path / "reports", tmp_path / "public" / "demo-data.json"
    assert main(["generate", "--out", str(data)]) == 0
    assert (data / "billing_export.csv").exists()
    assert main(["audit", "--data", str(data), "--out", str(out), "--snapshot", str(snap)]) == 0
    assert (out / "executive-report.html").exists() and (out / "findings.csv").exists()
    report = json.loads((out / "audit-report.json").read_text())
    snapshot = json.loads(snap.read_text())
    assert snapshot == report
    assert 17_000 <= snapshot["summary"]["total_monthly_spend"] <= 19_000
    assert "Total monthly spend" in capsys.readouterr().out
