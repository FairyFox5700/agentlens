import { vi } from "vitest";
import type { DashboardSummary, Experiment, RegressionReport, Span, TraceDetail } from "@/lib/types";

export function jsonResponse(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), { status, headers: { "content-type": "application/json" } });
}

export function errorResponse(status: number, code: string, message: string): Response {
  return jsonResponse({ error: { code, message, details: null } }, status);
}

/** Install a fetch mock routing by URL substring. Unmatched URLs fail the test loudly. */
export function mockFetch(routes: Record<string, () => Response | Promise<Response>>) {
  const calls: { url: string; init?: RequestInit }[] = [];
  const fn = vi.fn(async (input: RequestInfo | URL, init?: RequestInit) => {
    const url = String(input);
    calls.push({ url, init });
    const key = Object.keys(routes).find((k) => url.includes(k));
    if (!key) throw new Error(`unmocked fetch: ${url}`);
    return routes[key]!();
  });
  vi.stubGlobal("fetch", fn);
  return { fn, calls };
}

export const emptySummary: DashboardSummary = {
  data_source: "empty",
  experiments: { total: 0, by_status: {} },
  datasets: 0,
  applications: 0,
  avg_quality_score: null,
  hallucination_rate: null,
  traces: { total: 0, p95_ms: null, error_rate: null, source_breakdown: { live: 0, seeded_demo: 0 } },
  llm_requests: 0,
  regression_count: 0,
  active_alerts: 0,
  estimated_cost_usd: null,
  recent_experiments: [],
  recent_regressions: [],
  source_breakdown: { live: 0, seeded_demo: 0 },
};

export function experiment(over: Partial<Experiment> = {}): Experiment {
  return {
    id: "e1111111-0000-0000-0000-000000000000", name: "baseline-run", dataset_id: "d1", dataset_version: 1,
    application_id: null, application_type: "llm", app_config: { adapter: "mock-llm" }, eval_config: {}, run_config: {},
    regression_policy: {}, baseline_experiment_id: null, status: "completed", total_cases: 40, completed_cases: 40,
    failed_cases: 0, attempts: 1, results_digest: "a".repeat(64), error: null, source: "seeded_demo",
    created_at: "2025-10-09T08:00:00Z", queued_at: null, started_at: null, finished_at: null,
    metrics: [
      { name: "pass_rate", value: 0.875, n: 40, direction: "higher", kind: "deterministic" },
      { name: "p95_latency_ms", value: 1800, n: 40, direction: "lower", kind: "reliability" },
      { name: "estimated_cost_usd", value: null, n: 0, direction: "lower", kind: "cost" },
    ],
    ...over,
  };
}

export function span(over: Partial<Span> & Pick<Span, "span_id">): Span {
  return {
    parent_span_id: null, name: "span", kind: "other", operation: null, agent_name: null, tool_name: null,
    model_provider: null, model_name: null, start_offset_ms: 0, duration_ms: 10, status: "ok", error_type: null,
    status_message: null, input_tokens: 0, output_tokens: 0, retry_count: 0, cost_estimate: null, attributes: {}, events: [],
    ...over,
  };
}

export const trace: TraceDetail = {
  trace_id: "0af7651916cd43dd8448eb211c80319c", name: "invoke_agent qualifier", status: "error", application_id: "agentflow-demo",
  workflow_id: "wf-1", experiment_id: null, case_id: null, duration_ms: 1000, span_count: 3, error_count: 1,
  input_tokens: 120, output_tokens: 30, origin: "ingest", source: "live",
  spans: [
    span({ span_id: "root", name: "invoke_agent qualifier", kind: "agent", agent_name: "qualifier", duration_ms: 1000 }),
    span({ span_id: "llm", parent_span_id: "root", name: "chat gpt-x", kind: "llm", model_name: "gpt-x", model_provider: "openai", start_offset_ms: 100, duration_ms: 300 }),
    span({ span_id: "tool", parent_span_id: "llm", name: "execute_tool crm_lookup", kind: "tool", tool_name: "crm_lookup", start_offset_ms: 450, duration_ms: 500, status: "error", error_type: "TimeoutError", retry_count: 2 }),
  ],
  root_cause: { span_id: "tool", tool_name: "crm_lookup", error_type: "TimeoutError", agent_name: "qualifier" },
  evaluation: null,
};

export const report: RegressionReport = {
  verdict: "regression", severity: "major", verdict_reason: "exact_match dropped 0.50 (threshold 0.05)",
  metrics: [
    { metric: "exact_match", baseline: 1, candidate: 0.5, delta: -0.5, relative_change: -0.5, direction: "higher", status: "regressed", significant: true, p_value: 0.00001 },
    { metric: "p95_latency_ms", baseline: 1800, candidate: 1900, delta: 100, relative_change: 0.055, direction: "lower", status: "unchanged", significant: false, p_value: null },
  ],
  flips: { pass_to_fail: 20, fail_to_pass: 0, unchanged: 20 },
  affected_cases: [{ case_id: "t_001", baseline_passed: true, candidate_passed: false, baseline_trace_id: "b".repeat(32), candidate_trace_id: "c".repeat(32) }],
  potential_explanation: ["accuracy parameter changed"], recommended_investigation: ["inspect failing traces"],
  policy: { min_samples: 30 }, sample_sizes: { baseline: 40, candidate: 40 },
  config_diff: { app_config: { "params.accuracy": [1, 0.5] } },
};
