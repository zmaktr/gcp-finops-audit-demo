import { useMemo, useState } from 'react';
import type { AuditData, DataSource, Finding } from '../types';
import { usd } from '../format';
import { backendReportUrl } from '../api';
import { renderReportHtml } from '../reportHtml';
import { SeverityBadge } from './Badges';

interface Props {
  data: AuditData;
  source: DataSource;
  onSelect: (f: Finding) => void;
}

export default function PlanView({ data, source, onSelect }: Props) {
  const [showPreview, setShowPreview] = useState(false);
  const html = useMemo(() => renderReportHtml(data), [data]);
  const byId = useMemo(() => new Map(data.findings.map((f) => [f.id, f])), [data.findings]);
  const s = data.summary;
  let cumulative = 0;

  const openReport = () => {
    if (source === 'api') {
      window.open(backendReportUrl(), '_blank', 'noopener');
      return;
    }
    const url = URL.createObjectURL(new Blob([html], { type: 'text/html' }));
    window.open(url, '_blank', 'noopener');
    setTimeout(() => URL.revokeObjectURL(url), 60_000);
  };

  const download = () => {
    if (source === 'api') {
      window.location.href = backendReportUrl(true);
      return;
    }
    const url = URL.createObjectURL(new Blob([html], { type: 'text/html' }));
    const a = document.createElement('a');
    a.href = url;
    a.download = 'gcp-finops-executive-report.html';
    document.body.appendChild(a);
    a.click();
    a.remove();
    setTimeout(() => URL.revokeObjectURL(url), 10_000);
  };

  return (
    <div className="plan">
      <div className="card report-cta">
        <div>
          <h3>14-Day Executive Report</h3>
          <p className="muted">
            Standalone, print-friendly HTML: executive summary, spend breakdown, findings, evidence and this remediation plan.
            {source === 'api' ? ' Served by the FastAPI backend (/api/report.html).' : ' Backend offline — generated in your browser from the static snapshot.'}
          </p>
          <p className="muted small">To get a PDF, open the report and use your browser's <b>Print → Save as PDF</b> (print CSS included).</p>
        </div>
        <div className="cta-buttons">
          <button className="btn primary" onClick={openReport}>Open report ↗</button>
          <button className="btn" onClick={download}>Download HTML</button>
          <button className="btn ghost" onClick={() => setShowPreview((v) => !v)}>{showPreview ? 'Hide preview' : 'Inline preview'}</button>
        </div>
      </div>

      {showPreview && (
        <div className="card preview">
          <iframe title="Executive report preview" {...(source === 'api' ? { src: backendReportUrl() } : { srcDoc: html })} />
        </div>
      )}

      <div className="timeline" aria-label="14-day timeline">
        {Array.from({ length: 14 }, (_, i) => i + 1).map((d) => {
          const ph = data.plan.find((p) => d >= p.start_day && d <= p.end_day);
          return <div key={d} className={`tick ph-${ph?.id}`} title={ph ? `${ph.days}: ${ph.label}` : ''}>D{d}</div>;
        })}
      </div>

      <div className="phases">
        {data.plan.map((ph) => {
          cumulative += ph.monthly_savings;
          return (
            <section key={ph.id} className={`card phase ph-${ph.id}`}>
              <header>
                <div>
                  <div className="phase-days">{ph.days}</div>
                  <h3>{ph.label}</h3>
                </div>
                <div className="phase-sav">
                  <div className="save">{usd(ph.monthly_savings)}<span className="muted">/mo</span></div>
                  <div className="muted small">cumulative {usd(cumulative)}/mo</div>
                </div>
              </header>
              <p className="muted small">{ph.description}</p>
              <ul className="tasks">
                {ph.tasks.map((t) => (
                  <li key={t.finding_id}>
                    <button onClick={() => { const f = byId.get(t.finding_id); if (f) onSelect(f); }}>
                      <div className="task-top">
                        <span className="mono muted">{t.finding_id}</span>
                        <SeverityBadge value={t.severity} />
                        <span className="task-sav">{usd(t.monthly_savings)}</span>
                      </div>
                      <div className="task-title">{t.title}</div>
                      <div className="muted small">{t.action}</div>
                    </button>
                  </li>
                ))}
              </ul>
            </section>
          );
        })}
      </div>
      <p className="muted small center">
        Executing all three phases reduces run-rate from {usd(s.total_monthly_spend)} to {usd(s.optimized_monthly_spend)} per month
        ({usd(s.total_annual_savings)} annualized) — synthetic reference figures.
      </p>
    </div>
  );
}
