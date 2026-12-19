// Client-side port of backend/gcp_finops_audit/report.py.
// Used when the FastAPI backend is unreachable so the executive report still works from the static snapshot.
import type { AuditData, SeriesPoint, ServiceRow } from './types';
import { humanizeKey } from './format';

const SEV_COLORS = { high: '#c2410c', medium: '#b45309', low: '#4b5563' } as const;
const SEV_BG = { high: '#ffedd5', medium: '#fef3c7', low: '#f3f4f6' } as const;

const esc = (v: unknown): string =>
  String(v).replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;').replace(/"/g, '&quot;').replace(/'/g, '&#x27;');

const money = (n: number, d = 0): string =>
  `$${n.toLocaleString('en-US', { minimumFractionDigits: d, maximumFractionDigits: d })}`;

function serviceBars(services: ServiceRow[]): string {
  const peak = Math.max(1, ...services.map((s) => s.monthly_spend));
  return services
    .map(
      (s) => `
      <div class="bar-row">
        <div class="bar-label">${esc(s.service)}</div>
        <div class="bar-track">
          <div class="bar spend" style="width:${((100 * s.monthly_spend) / peak).toFixed(1)}%"></div>
          <div class="bar save" style="width:${((100 * s.monthly_savings) / peak).toFixed(1)}%"></div>
        </div>
        <div class="bar-value">${money(s.monthly_spend)}<span class="muted"> / save ${money(s.monthly_savings)}</span></div>
      </div>`,
    )
    .join('');
}

function trendSvg(monthly: SeriesPoint[], optimized: number): string {
  const w = 560, h = 180, pad = 30;
  const vals = [...monthly.map((m) => Number(m.total)), optimized];
  const labels = [...monthly.map((m) => String(m.month)), 'After plan'];
  const peak = Math.max(...vals) * 1.15;
  const n = vals.length;
  const slot = (w - 2 * pad) / n;
  const bw = slot * 0.55;
  const parts = [`<svg viewBox="0 0 ${w} ${h + 40}" width="100%" class="trend" role="img" aria-label="Monthly spend trend">`,
    `<line x1="${pad}" y1="${h}" x2="${w - pad}" y2="${h}" stroke="#d1d5db"/>`];
  vals.forEach((v, i) => {
    const bh = ((h - 20) * v) / peak;
    const x = pad + i * slot + (slot - bw) / 2;
    const color = i === n - 1 ? '#059669' : '#2563eb';
    parts.push(`<rect x="${x.toFixed(1)}" y="${(h - bh).toFixed(1)}" width="${bw.toFixed(1)}" height="${bh.toFixed(1)}" rx="3" fill="${color}"/>`);
    parts.push(`<text x="${(x + bw / 2).toFixed(1)}" y="${(h - bh - 6).toFixed(1)}" text-anchor="middle" font-size="12" fill="#111827">${money(v)}</text>`);
    parts.push(`<text x="${(x + bw / 2).toFixed(1)}" y="${h + 18}" text-anchor="middle" font-size="12" fill="#4b5563">${esc(labels[i])}</text>`);
  });
  parts.push('</svg>');
  return parts.join('');
}

const CSS = `
  :root { --ink:#111827; --muted:#6b7280; --line:#e5e7eb; --brand:#2563eb; --save:#059669; }
  * { box-sizing:border-box; }
  body { margin:0; font:14px/1.5 -apple-system,BlinkMacSystemFont,"Segoe UI",Roboto,Helvetica,Arial,sans-serif; color:var(--ink); background:#f8fafc; }
  .page { max-width:1000px; margin:0 auto; padding:32px 28px 48px; background:#fff; }
  .disclaimer { background:#fffbeb; border:1px solid #f59e0b; color:#78350f; padding:10px 14px; border-radius:8px; font-size:13px; margin-bottom:20px; }
  header h1 { margin:0 0 4px; font-size:26px; letter-spacing:-0.01em; }
  header .sub { color:var(--muted); }
  h2 { font-size:18px; margin:32px 0 12px; padding-bottom:6px; border-bottom:2px solid var(--line); }
  h3 { font-size:15px; margin:0 0 6px; }
  .kpis { display:grid; grid-template-columns:repeat(4,1fr); gap:12px; margin-top:20px; }
  .kpi { border:1px solid var(--line); border-radius:10px; padding:14px; }
  .kpi .label { color:var(--muted); font-size:12px; text-transform:uppercase; letter-spacing:.04em; }
  .kpi .value { font-size:24px; font-weight:700; margin-top:4px; }
  .kpi.save .value { color:var(--save); }
  .muted { color:var(--muted); } .small { font-size:12px; } .nowrap { white-space:nowrap; }
  svg.trend { max-width:640px; display:block; margin:0 auto; }
  .mono { font-family:ui-monospace,SFMono-Regular,Menlo,monospace; font-size:12px; color:#374151; }
  .bar-row { display:grid; grid-template-columns:190px 1fr 210px; align-items:center; gap:10px; margin:6px 0; }
  .bar-track { position:relative; height:18px; background:#f3f4f6; border-radius:4px; }
  .bar { position:absolute; left:0; top:0; bottom:0; border-radius:4px; }
  .bar.spend { background:#93c5fd; } .bar.save { background:var(--save); height:8px; top:5px; }
  .bar-value { font-variant-numeric:tabular-nums; font-size:13px; }
  .legend span { display:inline-flex; align-items:center; gap:6px; margin-right:16px; font-size:12px; color:var(--muted); }
  .legend i { width:12px; height:12px; border-radius:3px; display:inline-block; }
  table { width:100%; border-collapse:collapse; }
  th, td { text-align:left; padding:8px 6px; border-bottom:1px solid var(--line); vertical-align:top; }
  th { font-size:12px; color:var(--muted); text-transform:uppercase; letter-spacing:.03em; }
  td.num, th.num { text-align:right; font-variant-numeric:tabular-nums; white-space:nowrap; }
  .pill { display:inline-block; padding:1px 8px; border-radius:999px; font-size:12px; font-weight:600; text-transform:capitalize; }
  .phases { display:grid; grid-template-columns:repeat(3,1fr); gap:12px; }
  .phase { border:1px solid var(--line); border-radius:10px; padding:14px; }
  .phase-head { display:flex; justify-content:space-between; gap:8px; }
  .phase-days { font-weight:700; color:var(--brand); }
  .phase-label { font-weight:600; }
  .phase-sav { text-align:right; font-weight:700; color:var(--save); }
  .phase ol { padding-left:18px; margin:8px 0 0; font-size:13px; }
  .phase li { margin-bottom:4px; }
  .evidence { border:1px solid var(--line); border-radius:10px; padding:14px; margin-bottom:12px; }
  .kv td { padding:4px 6px; font-size:13px; }
  footer { margin-top:36px; padding-top:14px; border-top:1px solid var(--line); color:var(--muted); font-size:12px; }
  @media (max-width:760px) { .kpis, .phases { grid-template-columns:1fr 1fr; } .bar-row { grid-template-columns:1fr; } }
  @media print {
    @page { size:A4; margin:14mm; }
    body { background:#fff; font-size:11.5px; }
    .page { max-width:none; padding:0; }
    .no-print { display:none !important; }
    h2 { break-after:avoid; }
    .phase, .evidence, .kpi, tr { break-inside:avoid; }
    .bar, .pill, .disclaimer, rect { -webkit-print-color-adjust:exact; print-color-adjust:exact; }
  }`;

export function renderReportHtml(audit: AuditData): string {
  const { meta, summary: s, services, findings, plan } = audit;
  const sev = s.findings_by_severity;
  const disclaimer = esc(meta.disclaimer);
  const topTxt = findings.slice(0, 3).map((f) => `${esc(f.title)} (${money(f.monthly_savings)}/mo)`).join('; ');

  const findingsRows = findings
    .map(
      (f) => `
        <tr>
          <td class="mono nowrap">${esc(f.id)}</td>
          <td>${esc(f.title)}<div class="muted small">${esc(f.recommendation)}</div></td>
          <td>${esc(f.service)}</td>
          <td><span class="pill" style="color:${SEV_COLORS[f.severity]};background:${SEV_BG[f.severity]}">${esc(f.severity)}</span></td>
          <td>${esc(f.effort)}</td>
          <td class="num">${money(f.monthly_savings)}</td>
          <td class="num">${money(f.annual_savings)}</td>
          <td class="nowrap">${esc(f.phase.days)}</td>
        </tr>`,
    )
    .join('');

  const planHtml = plan
    .map((ph) => {
      const tasks = ph.tasks
        .map((t) => `<li><span class="mono">${esc(t.finding_id)}</span> ${esc(t.title)} <span class="muted">— ${money(t.monthly_savings)}/mo</span></li>`)
        .join('');
      return `
      <div class="phase">
        <div class="phase-head">
          <div><div class="phase-days">${esc(ph.days)}</div><div class="phase-label">${esc(ph.label)}</div></div>
          <div class="phase-sav">${money(ph.monthly_savings)}/mo<div class="muted small">${money(ph.annual_savings)}/yr</div></div>
        </div>
        <p class="muted small">${esc(ph.description)}</p>
        <ol>${tasks || '<li class="muted">No actions in this phase.</li>'}</ol>
      </div>`;
    })
    .join('');

  const evidence = findings
    .slice(0, 5)
    .map((f) => {
      const ev = Object.entries(f.evidence)
        .map(([k, v]) => `<tr><td>${esc(humanizeKey(k))}</td><td class="num">${esc(v === true ? 'True' : v === false ? 'False' : v)}</td></tr>`)
        .join('');
      const steps = f.remediation_steps.map((st) => `<li>${esc(st)}</li>`).join('');
      return `
      <div class="evidence">
        <h3><span class="mono">${esc(f.id)}</span> ${esc(f.title)}</h3>
        <p><strong>Savings:</strong> ${money(f.monthly_savings, 2)}/mo (${f.savings_pct}% of ${money(f.monthly_cost, 2)})
           · <strong>Severity:</strong> ${esc(f.severity)} · <strong>Effort:</strong> ${esc(f.effort)}
           · <strong>Confidence:</strong> ${esc(f.confidence)}</p>
        <table class="kv">${ev}</table>
        <p><strong>Recommendation:</strong> ${esc(f.recommendation)}</p>
        <ol class="small">${steps}</ol>
      </div>`;
    })
    .join('');

  return `<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>14-Day GCP Cost Audit — Executive Report (Synthetic Reference Demo)</title>
<style>${CSS}</style>
</head>
<body>
<div class="page">
  <div class="disclaimer">${disclaimer}</div>
  <header>
    <h1>14-Day GCP Cost Audit — Executive Report</h1>
    <div class="sub">Audit month ${esc(s.audit_month)} · data window ${esc(s.window_start)} → ${esc(s.window_end)} ·
      ${meta.row_count.toLocaleString('en-US')} billing rows · ${meta.resource_count} resources</div>
    <p class="no-print muted small">Tip: use your browser's Print → “Save as PDF” to export this report. (Generated client-side from the static snapshot.)</p>
  </header>

  <div class="kpis">
    <div class="kpi"><div class="label">Monthly spend</div><div class="value">${money(s.total_monthly_spend)}</div>
      <div class="muted small">net of ${money(-s.monthly_credits)} credits</div></div>
    <div class="kpi save"><div class="label">Identified savings / mo</div><div class="value">${money(s.total_monthly_savings)}</div>
      <div class="muted small">${s.findings_count} findings</div></div>
    <div class="kpi save"><div class="label">Annualized savings</div><div class="value">${money(s.total_annual_savings)}</div>
      <div class="muted small">12 × monthly</div></div>
    <div class="kpi"><div class="label">Savings potential</div><div class="value">${s.savings_pct}%</div>
      <div class="muted small">→ ${money(s.optimized_monthly_spend)}/mo after plan</div></div>
  </div>

  <h2>Executive summary</h2>
  <p>The audit analysed ${money(s.total_monthly_spend)} of monthly Google Cloud spend across ${services.length} service categories
     and identified <strong>${money(s.total_monthly_savings)}/month (${money(s.total_annual_savings)}/year, ${s.savings_pct}%)</strong>
     in savings across ${s.findings_count} findings (${sev.high} high, ${sev.medium} medium, ${sev.low} low severity).
     <strong>${money(s.quick_win_monthly_savings)}/month</strong> is achievable in the first three days through low-risk cleanups.</p>
  <p>Largest opportunities: ${topTxt}.</p>

  <h2>Spend &amp; savings by service</h2>
  <div class="legend"><span><i style="background:#93c5fd"></i>Monthly spend</span><span><i style="background:#059669"></i>Identified savings</span></div>
  ${serviceBars(services)}

  <h2>Monthly spend trend</h2>
  ${trendSvg(audit.timeseries.monthly, s.optimized_monthly_spend)}

  <h2>14-day remediation plan</h2>
  <div class="phases">${planHtml}</div>

  <h2>Findings (${s.findings_count})</h2>
  <table>
    <thead><tr><th>ID</th><th>Finding</th><th>Service</th><th>Severity</th><th>Effort</th>
      <th class="num">Monthly</th><th class="num">Annual</th><th>Phase</th></tr></thead>
    <tbody>${findingsRows}</tbody>
  </table>

  <h2>Evidence — top 5 findings</h2>
  ${evidence}

  <h2>Methodology &amp; assumptions</h2>
  <ul class="small">
    <li>Baseline = net cost (cost + credits) for audit month ${esc(s.audit_month)} from a BigQuery-export-shaped billing table.</li>
    <li>GKE node VMs and persistent disks are re-categorised from “Compute Engine” using GKE labels and PD SKUs.</li>
    <li>Rules run in a fixed order and claim resources to avoid double-counting; BigQuery Editions savings are computed on residual on-demand spend after other BigQuery fixes.</li>
    <li>${esc(meta.pricing_note)}</li>
    <li>Savings are estimates; validate each change with load tests and monitoring before and after.</li>
  </ul>

  <footer>
    ${disclaimer}<br>
    Generated by GCP Cloud Cost Audit &amp; FinOps Analyzer v${esc(meta.version)} · seed ${meta.seed}.
  </footer>
</div>
</body>
</html>
`;
}
