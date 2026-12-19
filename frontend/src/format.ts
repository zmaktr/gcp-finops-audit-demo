export const usd = (n: number, digits = 0): string =>
  n.toLocaleString('en-US', { style: 'currency', currency: 'USD', minimumFractionDigits: digits, maximumFractionDigits: digits });

export const usdCompact = (n: number): string =>
  Math.abs(n) >= 1000 ? `$${(n / 1000).toFixed(n >= 10000 ? 0 : 1)}k` : `$${Math.round(n)}`;

export const pct = (n: number): string => `${n.toFixed(1)}%`;

export const humanizeKey = (key: string): string => {
  const s = key
    .replace(/_usd$/, ' (USD)')
    .replace(/_pct$/, ' (%)')
    .replace(/_/g, ' ')
    .replace(/\btib\b/g, 'TiB')
    .replace(/\bgib\b/g, 'GiB')
    .replace(/\bvcpu\b/g, 'vCPU')
    .replace(/\bcpu\b/g, 'CPU')
    .replace(/\bmbps\b/g, 'Mbps')
    .replace(/\b90d\b/g, '90 days');
  return s.charAt(0).toUpperCase() + s.slice(1);
};

export const formatEvidence = (key: string, value: unknown): string => {
  if (value === null || value === undefined) return '—';
  if (typeof value === 'boolean') return value ? 'Yes' : 'No';
  if (typeof value === 'number') {
    if (key.endsWith('_usd')) return usd(value, 2);
    if (key.endsWith('_pct')) return `${value}%`;
    return value.toLocaleString('en-US');
  }
  return String(value);
};

export const monthLabel = (ym: string): string => {
  const [y, m] = ym.split('-').map(Number);
  return new Date(Date.UTC(y, m - 1, 1)).toLocaleString('en-US', { month: 'short', year: 'numeric', timeZone: 'UTC' });
};

export const shortDate = (iso: string): string => {
  const d = new Date(`${iso}T00:00:00Z`);
  return d.toLocaleString('en-US', { month: 'short', day: 'numeric', timeZone: 'UTC' });
};
