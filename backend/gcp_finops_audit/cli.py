"""Command-line interface.

    python -m gcp_finops_audit generate --out data/
    python -m gcp_finops_audit audit --data data/ --out reports/
"""

from __future__ import annotations

import argparse
import csv
import json
import sys
from pathlib import Path

from . import DISCLAIMER
from .analysis import run_audit
from .generator import DEFAULT_SEED, generate, load_dataset, write_dataset
from .report import money, render_report_html

REPO_ROOT = Path(__file__).resolve().parents[2]
DEFAULT_SNAPSHOT = REPO_ROOT / "frontend" / "public" / "demo-data.json"


def cmd_generate(args: argparse.Namespace) -> int:
    ds = generate(seed=args.seed)
    paths = write_dataset(ds, args.out)
    print(f"[synthetic] Generated {ds.meta['row_count']:,} billing rows for {ds.meta['resource_count']} resources "
          f"({ds.meta['window_start']} -> {ds.meta['window_end']}, seed={args.seed})")
    for kind, p in paths.items():
        print(f"  {kind:10s} {p}")
    return 0


def write_outputs(audit: dict, out_dir: Path, snapshot: Path | None) -> dict[str, Path]:
    out_dir.mkdir(parents=True, exist_ok=True)
    paths = {
        "json": out_dir / "audit-report.json",
        "html": out_dir / "executive-report.html",
        "csv": out_dir / "findings.csv",
    }
    paths["json"].write_text(json.dumps(audit, indent=2))
    paths["html"].write_text(render_report_html(audit))
    with paths["csv"].open("w", newline="") as fh:
        cols = ["id", "rule_id", "title", "service", "resource", "project_id", "severity", "effort",
                "monthly_cost", "monthly_savings", "annual_savings", "savings_pct", "confidence", "recommendation"]
        w = csv.DictWriter(fh, fieldnames=cols + ["phase"], extrasaction="ignore")
        w.writeheader()
        for f in audit["findings"]:
            w.writerow({**f, "phase": f["phase"]["days"]})
    if snapshot is not None:
        snapshot.parent.mkdir(parents=True, exist_ok=True)
        snapshot.write_text(json.dumps(audit, separators=(",", ":")))
        paths["snapshot"] = snapshot
    return paths


def cmd_audit(args: argparse.Namespace) -> int:
    data_dir = Path(args.data) if args.data else None
    if data_dir and (data_dir / "billing_export.csv").exists():
        ds = load_dataset(data_dir)
        source = f"{data_dir}/billing_export.csv"
    else:
        ds = generate(seed=args.seed)
        source = f"in-memory synthetic dataset (seed={args.seed})"
    audit = run_audit(ds)
    snapshot = None if args.no_snapshot else Path(args.snapshot)
    paths = write_outputs(audit, Path(args.out), snapshot)
    s = audit["summary"]
    print(f"[synthetic] {DISCLAIMER}\n")
    print(f"Source:                 {source}")
    print(f"Audit month:            {s['audit_month']}")
    print(f"Total monthly spend:    {money(s['total_monthly_spend'], 2)}")
    print(f"Identified savings:     {money(s['total_monthly_savings'], 2)}/mo  ({money(s['total_annual_savings'], 2)}/yr, {s['savings_pct']}%)")
    print(f"Findings:               {s['findings_count']}  (high {s['findings_by_severity']['high']}, "
          f"medium {s['findings_by_severity']['medium']}, low {s['findings_by_severity']['low']})")
    print()
    for p in audit["plan"]:
        print(f"  {p['days']:10s} {p['label']:30s} {len(p['finding_ids']):2d} actions  {money(p['monthly_savings'])}/mo")
    print()
    for kind, p in paths.items():
        print(f"  wrote {kind:9s} {p}")
    return 0


def build_parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(prog="gcp_finops_audit",
                                 description="GCP Cloud Cost Audit & FinOps Analyzer (synthetic reference demo)")
    sub = ap.add_subparsers(dest="command", required=True)

    g = sub.add_parser("generate", help="generate the synthetic billing export + resource inventory")
    g.add_argument("--out", default="data", help="output directory (default: data/)")
    g.add_argument("--seed", type=int, default=DEFAULT_SEED)
    g.set_defaults(func=cmd_generate)

    a = sub.add_parser("audit", help="run audit rules and write JSON/HTML/CSV reports")
    a.add_argument("--data", default="data", help="directory produced by `generate` (falls back to in-memory generation)")
    a.add_argument("--out", default="reports", help="report output directory (default: reports/)")
    a.add_argument("--seed", type=int, default=DEFAULT_SEED, help="seed used if --data has no dataset")
    a.add_argument("--snapshot", default=str(DEFAULT_SNAPSHOT), help="path for the frontend static snapshot JSON")
    a.add_argument("--no-snapshot", action="store_true", help="do not write the frontend snapshot")
    a.set_defaults(func=cmd_audit)
    return ap


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
