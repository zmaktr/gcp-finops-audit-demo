import type { Effort, Severity } from '../types';

const SEV_ICON: Record<Severity, string> = { high: '▲', medium: '■', low: '●' };

export function SeverityBadge({ value }: { value: Severity }) {
  return <span className={`badge sev-${value}`}><span aria-hidden="true">{SEV_ICON[value]}</span> {value}</span>;
}

export function EffortBadge({ value }: { value: Effort }) {
  return <span className={`badge effort`}>{value} effort</span>;
}
