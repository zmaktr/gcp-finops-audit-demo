import type { AuditData, DataSource } from './types';

export const API_BASE: string = (import.meta.env.VITE_API_BASE ?? 'http://localhost:8000').replace(/\/$/, '');

async function fetchWithTimeout(url: string, ms: number): Promise<Response> {
  const ctrl = new AbortController();
  const t = setTimeout(() => ctrl.abort(), ms);
  try {
    return await fetch(url, { signal: ctrl.signal });
  } finally {
    clearTimeout(t);
  }
}

/** Try the FastAPI backend first; fall back to the bundled static snapshot. */
export async function loadAuditData(): Promise<{ data: AuditData; source: DataSource }> {
  try {
    const res = await fetchWithTimeout(`${API_BASE}/api/report.json`, 2500);
    if (res.ok) return { data: (await res.json()) as AuditData, source: 'api' };
  } catch {
    /* backend not running — use static snapshot */
  }
  const res = await fetch(`${import.meta.env.BASE_URL}demo-data.json`);
  if (!res.ok) throw new Error(`Could not load demo-data.json (${res.status})`);
  return { data: (await res.json()) as AuditData, source: 'static' };
}

export const backendReportUrl = (download = false): string =>
  `${API_BASE}/api/report.html${download ? '?download=true' : ''}`;
