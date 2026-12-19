import { useEffect } from 'react';
import type { Finding } from '../types';
import { formatEvidence, humanizeKey, usd } from '../format';
import { EffortBadge, SeverityBadge } from './Badges';

export default function FindingDetail({ f, onClose }: { f: Finding | null; onClose: () => void }) {
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => e.key === 'Escape' && onClose();
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, [onClose]);
  if (!f) return null;
  return (
    <div className="drawer-backdrop" onClick={onClose}>
      <aside className="drawer" role="dialog" aria-modal="true" aria-label={f.title} onClick={(e) => e.stopPropagation()}>
        <div className="drawer-head">
          <div>
            <div className="mono muted">{f.id} · {f.rule_id}</div>
            <h2>{f.title}</h2>
            <div className="badges">
              <SeverityBadge value={f.severity} />
              <EffortBadge value={f.effort} />
              <span className="badge phase">{f.phase.days}</span>
              <span className="badge">{f.confidence} confidence</span>
            </div>
          </div>
          <button className="icon-btn" onClick={onClose} aria-label="Close">✕</button>
        </div>

        <div className="drawer-kpis">
          <div><div className="kpi-label">Current monthly cost</div><div className="kpi-value sm">{usd(f.monthly_cost, 2)}</div></div>
          <div><div className="kpi-label">Monthly savings</div><div className="kpi-value sm save">{usd(f.monthly_savings, 2)}</div></div>
          <div><div className="kpi-label">Annual savings</div><div className="kpi-value sm save">{usd(f.annual_savings, 0)}</div></div>
        </div>

        <dl className="meta-grid">
          <dt>Service</dt><dd>{f.service}</dd>
          <dt>Resource</dt><dd className="mono">{f.resource}</dd>
          <dt>Project</dt><dd className="mono">{f.project_id}</dd>
          <dt>Reduction</dt><dd>{f.savings_pct}% of resource cost</dd>
        </dl>

        <h4>Evidence</h4>
        <table className="kv">
          <tbody>
            {Object.entries(f.evidence).map(([k, v]) => (
              <tr key={k}><td>{humanizeKey(k)}</td><td className="num">{formatEvidence(k, v)}</td></tr>
            ))}
          </tbody>
        </table>

        <h4>Recommendation</h4>
        <p>{f.recommendation}</p>

        <h4>Remediation steps <span className="muted">({f.phase.days} · {f.phase.label})</span></h4>
        <ol className="steps">
          {f.remediation_steps.map((s, i) => <li key={i}><code>{s}</code></li>)}
        </ol>
        <p className="muted small">Synthetic reference demo — figures come from a generated dataset, not a real environment.</p>
      </aside>
    </div>
  );
}
