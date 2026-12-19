import { useCallback, useEffect, useState } from 'react';
import { loadAuditData, API_BASE } from './api';
import type { AuditData, DataSource, Finding } from './types';
import { pct, usd } from './format';
import { colorFor } from './theme';
import Kpis from './components/Kpis';
import ServiceChart from './components/ServiceChart';
import TrendChart from './components/TrendChart';
import FindingsTable, { type Filters } from './components/FindingsTable';
import FindingDetail from './components/FindingDetail';
import PlanView from './components/PlanView';
import { SeverityBadge } from './components/Badges';

type Tab = 'overview' | 'findings' | 'plan';
const EMPTY_FILTERS: Filters = { service: '', severity: '', effort: '', q: '' };
const TABS: Tab[] = ['overview', 'findings', 'plan'];

// Deep links: #overview, #findings, #plan, #finding=BQ-PART-001
function readHash(): { tab: Tab; finding: string | null } {
  const h = window.location.hash.replace(/^#/, '');
  if (h.startsWith('finding=')) return { tab: 'findings', finding: decodeURIComponent(h.slice(8)) };
  return { tab: (TABS as string[]).includes(h) ? (h as Tab) : 'overview', finding: null };
}

export default function App() {
  const [data, setData] = useState<AuditData | null>(null);
  const [source, setSource] = useState<DataSource>('static');
  const [error, setError] = useState<string | null>(null);
  const [tab, setTab] = useState<Tab>(() => readHash().tab);
  const [filters, setFilters] = useState<Filters>(EMPTY_FILTERS);
  const [selected, setSelected] = useState<Finding | null>(null);
  const close = useCallback(() => {
    setSelected(null);
    if (window.location.hash.startsWith('#finding=')) window.history.replaceState(null, '', `#${tab}`);
  }, [tab]);

  useEffect(() => {
    loadAuditData()
      .then(({ data, source }) => {
        setData(data);
        setSource(source);
        const { finding } = readHash();
        if (finding) setSelected(data.findings.find((f) => f.id === finding) ?? null);
      })
      .catch((e: unknown) => setError(e instanceof Error ? e.message : String(e)));
  }, []);

  useEffect(() => {
    if (!window.location.hash.startsWith('#finding=')) window.history.replaceState(null, '', `#${tab}`);
  }, [tab]);

  const filterService = (service: string) => {
    setFilters({ ...EMPTY_FILTERS, service });
    setTab('findings');
  };

  return (
    <div className="app">
      <div className="synthetic-banner" role="note">
        <strong>Synthetic reference demo</strong> — all data is generated from a synthetic ~$18,000/month SaaS GCP billing dataset.
        Not a real client, case study, or engagement result.
      </div>

      <header className="topbar">
        <div className="brand">
          <div className="logo" aria-hidden="true">
            <svg viewBox="0 0 32 32" width="30" height="30"><rect width="32" height="32" rx="7" fill="#1e3a8a" /><rect x="7" y="17" width="4" height="8" rx="1" fill="#93c5fd" /><rect x="14" y="11" width="4" height="14" rx="1" fill="#93c5fd" /><rect x="21" y="7" width="4" height="18" rx="1" fill="#00b894" /></svg>
          </div>
          <div>
            <h1>GCP Cloud Cost Audit &amp; FinOps Analyzer</h1>
            {data && <div className="muted small">Audit month {data.summary.audit_month} · {data.meta.row_count.toLocaleString()} billing rows · {data.meta.resource_count} resources</div>}
          </div>
        </div>
        <div className="topbar-right">
          {data && (
            <span className={`source-pill ${source}`} title={source === 'api' ? `Live from ${API_BASE}` : 'Backend unreachable — using bundled /demo-data.json'}>
              <span className="dot" /> {source === 'api' ? 'Live API' : 'Static demo data'}
            </span>
          )}
        </div>
      </header>

      <nav className="tabs" role="tablist">
        {([['overview', 'Overview'], ['findings', `Findings${data ? ` (${data.findings.length})` : ''}`], ['plan', '14-Day Executive Report']] as const).map(([id, label]) => (
          <button key={id} role="tab" aria-selected={tab === id} className={tab === id ? 'active' : ''} onClick={() => setTab(id)}>{label}</button>
        ))}
      </nav>

      <main>
        {error && <div className="card error">Failed to load data: {error}</div>}
        {!data && !error && <div className="loading">Loading audit…</div>}

        {data && tab === 'overview' && (
          <>
            <Kpis s={data.summary} />
            <div className="grid-2">
              <ServiceChart services={data.services} onSelect={filterService} />
              <TrendChart ts={data.timeseries} />
            </div>
            <div className="grid-2">
              <div className="card">
                <div className="card-head"><h3>Service breakdown</h3></div>
                <div className="table-wrap">
                  <table className="svc-table">
                    <thead><tr><th>Service</th><th className="num">Spend / mo</th><th className="num">Share</th><th className="num">Savings / mo</th><th className="num">Reducible</th></tr></thead>
                    <tbody>
                      {data.services.map((s) => (
                        <tr key={s.service} onClick={() => filterService(s.service)} className="clickable">
                          <td><span className="svc"><span className="dot" style={{ background: colorFor(s.service) }} />{s.service}</span></td>
                          <td className="num">{usd(s.monthly_spend)}</td>
                          <td className="num">{pct(s.share_pct)}</td>
                          <td className="num save">{s.monthly_savings ? usd(s.monthly_savings) : '—'}</td>
                          <td className="num">
                            <div className="meter" title={pct(s.savings_pct)}><span style={{ width: `${Math.min(100, s.savings_pct)}%` }} /></div>
                            {pct(s.savings_pct)}
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              </div>
              <div className="card">
                <div className="card-head">
                  <h3>Top opportunities</h3>
                  <button className="btn ghost sm" onClick={() => setTab('findings')}>All findings →</button>
                </div>
                <ul className="top-list">
                  {data.findings.slice(0, 6).map((f) => (
                    <li key={f.id}>
                      <button onClick={() => setSelected(f)}>
                        <div>
                          <div className="f-title">{f.title}</div>
                          <div className="muted small"><span className="mono">{f.id}</span> · {f.service} · {f.phase.days}</div>
                        </div>
                        <div className="right">
                          <div className="strong save">{usd(f.monthly_savings)}/mo</div>
                          <SeverityBadge value={f.severity} />
                        </div>
                      </button>
                    </li>
                  ))}
                </ul>
                <div className="sev-row">
                  {(['high', 'medium', 'low'] as const).map((s) => (
                    <button key={s} className="sev-chip" onClick={() => { setFilters({ ...EMPTY_FILTERS, severity: s }); setTab('findings'); }}>
                      <SeverityBadge value={s} /> <b>{data.summary.findings_by_severity[s]}</b>
                    </button>
                  ))}
                </div>
              </div>
            </div>
            <details className="card rules">
              <summary><h3>Audit rules ({data.rules.length})</h3><span className="muted small">How each finding is detected</span></summary>
              <div className="table-wrap">
                <table>
                  <thead><tr><th>Rule</th><th>Service</th><th>Detects</th><th>Phase</th></tr></thead>
                  <tbody>
                    {data.rules.map((r) => (
                      <tr key={r.id}><td><div className="strong">{r.name}</div><div className="mono muted small">{r.prefix} · {r.id}</div></td><td>{r.service}</td><td className="small">{r.detects}</td><td className="nowrap">{r.phase}</td></tr>
                    ))}
                  </tbody>
                </table>
              </div>
            </details>
          </>
        )}

        {data && tab === 'findings' && (
          <FindingsTable findings={data.findings} services={data.services.map((s) => s.service)} filters={filters} onFilters={setFilters} onSelect={setSelected} />
        )}

        {data && tab === 'plan' && <PlanView data={data} source={source} onSelect={setSelected} />}
      </main>

      <footer className="footer">
        <p>
          {data?.meta.disclaimer ?? 'SYNTHETIC REFERENCE DEMO — all data is synthetic.'}
        </p>
        <p className="muted">{data?.meta.pricing_note} · v{data?.meta.version} · MIT License</p>
      </footer>

      <FindingDetail f={selected} onClose={close} />
    </div>
  );
}
