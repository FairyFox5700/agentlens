/**
 * Wire types for the AgentLens backend API. They mirror the backend contract tests
 * (backend/tests/*) and every field that the backend may legitimately leave empty is nullable here,
 * so the UI can render "no data" instead of inventing numbers.
 */

export type DataSource = "live" | "seeded_demo";
/** Dashboard-level classification of the data behind a number. */
export type DataSourceSummary = DataSource | "mixed" | "empty";
export type ApplicationType = "llm" | "rag" | "agent";

export interface Page<T> {
  items: T[];
  total: number;
  limit: number;
  offset: number;
}

export interface ApiErrorBody {
  error: { code: string; message: string; details?: unknown };
}

// ---------------------------------------------------------------- datasets
export interface Dataset {
  id: string;
  name: string;
  description: string;
  application_type: ApplicationType;
  source: DataSource;
  latest_version: number;
  case_count: number;
  created_at: string;
}

export interface DatasetVersion {
  id: string;
  dataset_id: string;
  version: number;
  parent_version: number | null;
  content_hash: string;
  case_count: number;
  note: string;
  created_at: string;
  deduplicated?: boolean;
}

export interface TestCase {
  id: string;
  input: Record<string, unknown>;
  expected_output: Record<string, unknown>;
  expected_documents: string[];
  expected_tool_calls: Record<string, unknown>[];
  metadata: Record<string, unknown>;
  tags: string[];
}

export interface ApplicationVersion {
  id: string;
  label: string;
  adapter: string;
  model: string;
  prompt_version: string;
  params: Record<string, unknown>;
  created_at: string;
}

export interface Application {
  id: string;
  name: string;
  application_type: ApplicationType;
  description: string;
  source: DataSource;
  created_at: string;
  versions: ApplicationVersion[];
}

// ---------------------------------------------------------------- experiments
export type ExperimentStatus = "created" | "queued" | "running" | "completed" | "failed" | "cancelled";

export interface MetricValue {
  name: string;
  value: number | null;
  n: number;
  direction: "higher" | "lower";
  kind: string;
}

export interface Experiment {
  id: string;
  name: string;
  dataset_id: string;
  dataset_version: number;
  application_id: string | null;
  application_type: ApplicationType;
  app_config: Record<string, unknown>;
  eval_config: Record<string, unknown>;
  run_config: Record<string, unknown>;
  regression_policy: Record<string, unknown>;
  baseline_experiment_id: string | null;
  status: ExperimentStatus;
  total_cases: number;
  completed_cases: number;
  failed_cases: number;
  attempts: number;
  results_digest: string | null;
  error: string | null;
  source: DataSource;
  partial?: boolean;
  regression_report_id?: string | null;
  created_at: string;
  queued_at: string | null;
  started_at: string | null;
  finished_at: string | null;
  metrics: MetricValue[];
}

export interface ScoreResult {
  metric_name: string;
  score: number | null;
  passed: boolean | null;
  reasoning: string;
  evidence: Record<string, unknown>[];
  metadata: Record<string, unknown>;
}

export interface EvaluationResult {
  case_id: string;
  status: "ok" | "error" | "timeout";
  error: string | null;
  output: Record<string, unknown>;
  retrieved: Record<string, unknown>[];
  tool_calls: { name: string; status?: string; error?: string | null; arguments?: Record<string, unknown> }[];
  scores: Record<string, ScoreResult>;
  passed: boolean;
  latency_ms: number;
  input_tokens: number;
  output_tokens: number;
  model_calls: number;
  retries: number;
  trace_id: string | null;
}

// ---------------------------------------------------------------- regression
export type Verdict = "regression" | "improvement" | "no_change" | "inconclusive";
export type MetricStatus = "regressed" | "improved" | "unchanged" | "insufficient_data";

export interface MetricComparison {
  metric: string;
  baseline: number | null;
  candidate: number | null;
  delta: number | null;
  relative_change: number | null;
  direction: "higher" | "lower";
  status: MetricStatus;
  significant: boolean;
  p_value: number | null;
  ci95?: [number, number] | null;
}

export interface AffectedCase {
  case_id: string;
  baseline_passed: boolean;
  candidate_passed: boolean;
  baseline_trace_id?: string | null;
  candidate_trace_id?: string | null;
}

export interface RegressionReport {
  verdict: Verdict;
  severity: string;
  verdict_reason?: string;
  metrics: MetricComparison[];
  flips: { pass_to_fail: number; fail_to_pass: number; unchanged: number };
  affected_cases: AffectedCase[];
  potential_explanation: string[] | string;
  recommended_investigation: string[] | string;
  policy: Record<string, unknown>;
  sample_sizes: { baseline: number; candidate: number };
  config_diff: Record<string, Record<string, [unknown, unknown]> | [unknown, unknown] | null>;
}

export interface RegressionSummary {
  id: string;
  candidate_experiment_id: string;
  baseline_experiment_id: string;
  verdict: Verdict;
  severity: string;
  source?: DataSource;
  created_at: string;
}

export interface RegressionDetail extends RegressionSummary {
  report: RegressionReport;
}

// ---------------------------------------------------------------- traces
export interface TraceSummary {
  trace_id: string;
  name: string;
  status: "ok" | "error";
  application_id: string | null;
  workflow_id: string | null;
  experiment_id: string | null;
  case_id: string | null;
  start_time?: string;
  duration_ms: number;
  span_count: number;
  error_count: number;
  input_tokens: number;
  output_tokens: number;
  origin: "experiment" | "ingest";
  source: DataSource;
}

export interface SpanEvent {
  name: string;
  time?: string;
  attributes?: Record<string, unknown>;
}

export interface Span {
  span_id: string;
  parent_span_id: string | null;
  name: string;
  kind: string;
  operation: string | null;
  agent_name: string | null;
  tool_name: string | null;
  model_provider: string | null;
  model_name: string | null;
  start_offset_ms: number;
  duration_ms: number;
  status: "ok" | "error";
  error_type: string | null;
  status_message: string | null;
  input_tokens: number;
  output_tokens: number;
  retry_count: number;
  cost_estimate: number | null;
  attributes: Record<string, unknown>;
  events: SpanEvent[];
}

export interface RootCause {
  span_id: string;
  tool_name: string | null;
  error_type: string | null;
  agent_name: string | null;
  [k: string]: unknown;
}

export interface TraceEvaluation {
  experiment_id: string;
  case_id: string;
  passed: boolean;
  scores: Record<string, ScoreResult>;
}

export interface TraceDetail extends TraceSummary {
  spans: Span[];
  root_cause: RootCause | null;
  evaluation: TraceEvaluation | null;
}

// ---------------------------------------------------------------- dashboard
export interface DashboardSummary {
  data_source: DataSourceSummary;
  experiments: { total: number; by_status: Record<string, number> };
  datasets: number;
  applications: number;
  avg_quality_score: number | null;
  hallucination_rate: number | null;
  traces: {
    total: number;
    p95_ms: number | null;
    error_rate: number | null;
    source_breakdown: { live: number; seeded_demo: number };
  };
  llm_requests: number;
  regression_count: number;
  active_alerts: number;
  estimated_cost_usd: number | null;
  recent_experiments: Experiment[];
  recent_regressions: RegressionSummary[];
  source_breakdown: { live: number; seeded_demo: number };
}

// ---------------------------------------------------------------- alerts
export type AlertSeverity = "low" | "medium" | "high" | "critical";
export type AlertOperator = ">" | ">=" | "<" | "<=";

export interface AlertRule {
  id: string;
  name: string;
  metric: string;
  operator: AlertOperator;
  threshold: number;
  window_minutes: number;
  min_samples: number;
  severity: AlertSeverity;
  cooldown_minutes: number;
  webhook_url?: string | null;
  notification_status: string;
}

export interface AlertRuleInput {
  name: string;
  metric: string;
  operator: AlertOperator;
  threshold: number;
  window_minutes: number;
  min_samples: number;
  severity: AlertSeverity;
  cooldown_minutes: number;
  webhook_url?: string;
}

export interface AlertEvent {
  id: string;
  rule_id: string;
  metric: string;
  severity: AlertSeverity;
  value: number;
  threshold: number;
  samples: number;
  status: "active" | "resolved";
  notification_status: string;
  created_at?: string;
}

export interface AlertEvaluation {
  fired: number;
  rules: {
    rule_id?: string;
    name?: string;
    state: "ok" | "firing" | "cooldown" | "insufficient_samples" | string;
    samples: number;
    value: number | null;
  }[];
}
