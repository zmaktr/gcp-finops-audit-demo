import { useMemo, useState } from 'react';
import type { Effort, Finding, Severity } from '../types';
import { usd } from '../format';
import { colorFor } from '../theme';
import { SeverityBadge } from './Badges';

type SortKey = 'monthly_savings' | 'severity' | 'effort' | 'service' | 'id';
const SEV_RANK: Record<Severity, number> = { high: 0, medium: 1, low: 2 };
const EFFORT_RANK: Record<Effort, number> = { low: 0, medium: 1, high: 2 };

export interface Filters {
  service: string;
  severity: '' | Severity;
  effort: '' | Effort;
  q: string;
}

interface Props {
  findings: Finding[];
  services: string[];
  filters: Filters;
  onFilters: (f: Filters) => void;
  onSelect: (f: Finding) => void;
}

export default function FindingsTable({ findings, services, filters, onFilters, onSelect }: Props) {
  const [sort, setSort] = useState<{ key: SortKey; dir: 1 | -1 }>({ key: 'monthly_savings', dir: -1 });

  const rows = useMemo(() => {
    const q = filters.q.trim().toLowerCase();
    const list = findings.filter(
      (f) =>
        (!filters.service || f.service === filters.service) &&
        (!filters.severity || f.severity === filters.severity) &&
        (!filters.effort || f.effort === filters.effort) &&
        (!q || `${f.id} ${f.title} ${f.resource} ${f.recommendation}`.toLowerCase().includes(q)),
    );
    const val = (f: Finding): number | string => {
      switch (sort.key) {
        case 'severity': return SEV_RANK[f.severity];
        case 'effort': return EFFORT_RANK[f.effort];
        case 'service': return f.service;
        case 'id': return f.id;
        default: return f.monthly_savings;
      }
    };
    return [...list].sort((a, b) => {
      const va = val(a), vb = val(b);
      const c = typeof va === 'number' && typeof vb === 'number' ? va - vb : String(va).localeCompare(String(vb));
      return c !== 0 ? c * sort.dir : b.monthly_savings - a.monthly_savings;
    });
  }, [findings, filters, sort]);

  const total = rows.reduce((a, f) => a + f.monthly_savings, 0);
  const toggle = (key: SortKey) =>
    setSort((s) => (s.key === key ? { key, dir: (s.dir * -1) as 1 | -1 } : { key, dir: key === 'monthly_savings' ? -1 : 1 }));
  const arrow = (key: SortKey) => (sort.key === key ? (sort.dir === 1 ? ' ↑' : ' ↓') : '');
  const ariaSort = (key: SortKey) => (sort.key === key ? (sort.dir === 1 ? 'ascending' : 'descending') : 'none');
  const set = (patch: Partial<Filters>) => onFilters({ ...filters, ...patch });
  const active = filters.service || filters.severity || filters.effort || filters.q;

  return (
    <div className="card">
      <div className="filters" role="search">
        <input type="search" placeholder="Search findings, resources…" value={filters.q} onChange={(e) => set({ q: e.target.value })} aria-label="Search" />
        <select value={filters.service} onChange={(e) => set({ service: e.target.value })} aria-label="Service">
          <option value="">All services</option>
          {services.map((s) => <option key={s} value={s}>{s}</option>)}
        </select>
        <select value={filters.severity} onChange={(e) => set({ severity: e.target.value as Filters['severity'] })} aria-label="Severity">
          <option value="">All severities</option>
          <option value="high">High</option>
          <option value="medium">Medium</option>
          <option value="low">Low</option>
        </select>
        <select value={filters.effort} onChange={(e) => set({ effort: e.target.value as Filters['effort'] })} aria-label="Effort">
          <option value="">All efforts</option>
          <option value="low">Low effort</option>
          <option value="medium">Medium effort</option>
          <option value="high">High effort</option>
        </select>
        {active && <button className="btn ghost" onClick={() => onFilters({ service: '', severity: '', effort: '', q: '' })}>Clear</button>}
        <div className="filters-total">
          <b>{rows.length}</b> of {findings.length} findings · <b className="save">{usd(total)}</b>/mo
        </div>
      </div>
      <div className="table-wrap">
        <table className="findings">
          <thead>
            <tr>
              <th aria-sort={ariaSort('id')}><button onClick={() => toggle('id')}>ID{arrow('id')}</button></th>
              <th>Finding</th>
              <th aria-sort={ariaSort('service')}><button onClick={() => toggle('service')}>Service{arrow('service')}</button></th>
              <th aria-sort={ariaSort('severity')}><button onClick={() => toggle('severity')}>Severity{arrow('severity')}</button></th>
              <th aria-sort={ariaSort('effort')}><button onClick={() => toggle('effort')}>Effort{arrow('effort')}</button></th>
              <th className="num" aria-sort={ariaSort('monthly_savings')}><button onClick={() => toggle('monthly_savings')}>Savings / mo{arrow('monthly_savings')}</button></th>
              <th className="num hide-sm">Annual</th>
              <th className="hide-sm">Phase</th>
            </tr>
          </thead>
          <tbody>
            {rows.map((f) => (
              <tr key={f.id} onClick={() => onSelect(f)} tabIndex={0} onKeyDown={(e) => e.key === 'Enter' && onSelect(f)}>
                <td className="mono">{f.id}</td>
                <td>
                  <div className="f-title">{f.title}</div>
                  <div className="muted small mono">{f.resource}</div>
                </td>
                <td><span className="svc"><span className="dot" style={{ background: colorFor(f.service) }} />{f.service}</span></td>
                <td><SeverityBadge value={f.severity} /></td>
                <td className="cap">{f.effort}</td>
                <td className="num strong">{usd(f.monthly_savings)}</td>
                <td className="num hide-sm">{usd(f.annual_savings)}</td>
                <td className="hide-sm nowrap">{f.phase.days}</td>
              </tr>
            ))}
            {rows.length === 0 && (
              <tr><td colSpan={8} className="empty">No findings match these filters.</td></tr>
            )}
          </tbody>
        </table>
      </div>
    </div>
  );
}
