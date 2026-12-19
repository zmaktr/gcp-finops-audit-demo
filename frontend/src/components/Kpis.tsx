import type { Summary } from '../types';
import { pct, usd } from '../format';

export default function Kpis({ s }: { s: Summary }) {
  const cards = [
    { label: 'Total monthly spend', value: usd(s.total_monthly_spend), sub: `Net of ${usd(-s.monthly_credits)} credits · ${s.audit_month}`, tone: '' },
    { label: 'Identified monthly savings', value: usd(s.total_monthly_savings), sub: `${s.findings_count} findings · ${usd(s.quick_win_monthly_savings)} in quick wins`, tone: 'save' },
    { label: 'Annual savings', value: usd(s.total_annual_savings), sub: '12 × monthly run-rate', tone: 'save' },
    { label: 'Savings potential', value: pct(s.savings_pct), sub: `${usd(s.optimized_monthly_spend)}/mo after the 14-day plan`, tone: '' },
  ];
  return (
    <section className="kpis" aria-label="Key metrics">
      {cards.map((c) => (
        <div key={c.label} className={`card kpi ${c.tone}`}>
          <div className="kpi-label">{c.label}</div>
          <div className="kpi-value">{c.value}</div>
          <div className="kpi-sub">{c.sub}</div>
        </div>
      ))}
    </section>
  );
}
