// Mirrors the JSON produced by backend/gcp_finops_audit/analysis.py (run_audit).

export type Severity = 'high' | 'medium' | 'low';
export type Effort = 'low' | 'medium' | 'high';
export type PhaseId = 'quick-wins' | 'optimize' | 'strategic';

export interface Meta {
  title: string;
  synthetic: boolean;
  disclaimer: string;
  dataset: string;
  version: string;
  seed: number;
  generated_for: string;
  row_count: number;
  resource_count: number;
  pricing_note: string;
}

export interface Summary {
  audit_month: string;
  window_start: string;
  window_end: string;
  currency: string;
  total_monthly_spend: number;
  gross_monthly_cost: number;
  monthly_credits: number;
  total_monthly_savings: number;
  total_annual_savings: number;
  savings_pct: number;
  optimized_monthly_spend: number;
  quick_win_monthly_savings: number;
  findings_count: number;
  findings_by_severity: Record<Severity, number>;
  findings_by_effort: Record<Effort, number>;
  top_finding_ids: string[];
}

export interface ServiceRow {
  service: string;
  monthly_spend: number;
  share_pct: number;
  monthly_savings: number;
  annual_savings: number;
  savings_pct: number;
  findings_count: number;
}

export interface Finding {
  id: string;
  rule_id: string;
  title: string;
  service: string;
  resource: string;
  project_id: string;
  effort: Effort;
  monthly_cost: number;
  monthly_savings: number;
  evidence: Record<string, string | number | boolean | null>;
  recommendation: string;
  remediation_steps: string[];
  confidence: string;
  severity: Severity;
  annual_savings: number;
  savings_pct: number;
  phase: { id: PhaseId; label: string; days: string };
}

export interface PlanTask {
  finding_id: string;
  title: string;
  service: string;
  severity: Severity;
  monthly_savings: number;
  action: string;
}

export interface PlanPhase {
  id: PhaseId;
  label: string;
  days: string;
  start_day: number;
  end_day: number;
  description: string;
  finding_ids: string[];
  monthly_savings: number;
  annual_savings: number;
  tasks: PlanTask[];
}

export type SeriesPoint = Record<string, number | string>;

export interface Timeseries {
  services: string[];
  daily: SeriesPoint[];
  monthly: SeriesPoint[];
}

export interface RuleInfo {
  id: string;
  prefix: string;
  name: string;
  service: string;
  effort: Effort;
  phase: string;
  detects: string;
}

export interface AuditData {
  meta: Meta;
  summary: Summary;
  services: ServiceRow[];
  findings: Finding[];
  plan: PlanPhase[];
  timeseries: Timeseries;
  rules: RuleInfo[];
}

export type DataSource = 'api' | 'static';
