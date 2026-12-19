// Categorical palette (validated for CVD separation, fixed order — colour follows the entity, never its rank).
export const SERVICE_COLORS: Record<string, string> = {
  'Kubernetes Engine (GKE)': '#257de0',
  BigQuery: '#f47230',
  'Cloud Run': '#00b894',
  'Cloud SQL': '#f2a600',
  'Compute Engine': '#ee7fac',
  'Persistent Disk': '#008a17',
  'Cloud Storage': '#6a4ce2',
  Networking: '#ec4647',
};
export const colorFor = (service: string): string => SERVICE_COLORS[service] ?? '#8a8a8a';

export const SPEND_COLOR = '#257de0';
export const SAVINGS_COLOR = '#00b894';
export const GRID_COLOR = '#e8ebf0';
export const AXIS_TEXT = '#667085';
