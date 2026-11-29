"use client";

import Link from "next/link";
import { SourceBadge, SourceBanner } from "@/components/SourceBadge";
import { EmptyState, IdLink, PageHeader, Resource, StatCard, StatusBadge, Table } from "@/components/ui";
import { api } from "@/lib/api";
import { formatDate, formatMs, formatNumber, formatPercent, formatUsd } from "@/lib/format";
import type { DashboardSummary } from "@/lib/types";
import { useResource } from "@/lib/useResource";

export function DashboardView() {
  const state = useResource<DashboardSummary>("dashboard", (signal) => api.get("/dashboard/summary", undefined, signal));
  return (
    <>
      <PageHeader
        title="Dashboard"
        subtitle="Computed from persisted experiments and traces. Missing values show as — rather than zero."
        actions={
          <>
            {state.data ? <SourceBadge source={state.data.data_source} /> : null}
            <button type="button" className="btn" onClick={state.reload} disabled={state.refreshing}>
              {state.refreshing ? "Refreshing…" : "Refresh"}
            </button>
          </>
        }
      />
      <Resource state={state} loadingLabel="Loading dashboard…">
        {(s) => <DashboardBody s={s} />}
      </Resource>
    </>
  );
}

export function DashboardBody({ s }: { s: DashboardSummary }) {
  if (s.data_source === "empty") {
    return (
      <>
        <SourceBanner source="empty" />
        <EmptyState
          title="No evaluation data yet"
          hint="Create a dataset and run an experiment, or ingest OpenTelemetry traces to POST /v1/traces/ingest. Nothing on this page is fabricated."
          action={
            <Link href="/datasets" className="btn-primary">
              Go to datasets
            </Link>
          }
        />
      </>
    );
  }
  return (
    <>
      <SourceBanner source={s.data_source} />
      <div className="grid grid-cols-2 gap-3 md:grid-cols-4">
        <StatCard label="Experiments" value={formatNumber(s.experiments.total)} hint={Object.entries(s.experiments.by_status).map(([k, v]) => `${v} ${k}`).join(" · ") || undefined} />
        <StatCard label="Datasets" value={formatNumber(s.datasets)} hint={`${s.applications} application${s.applications === 1 ? "" : "s"}`} />
        <StatCard label="Avg quality (pass rate)" value={formatPercent(s.avg_quality_score)} hint="mean pass_rate across experiments" />
        <StatCard label="Hallucination rate" value={formatPercent(s.hallucination_rate)} hint="RAG experiments only" tone={s.hallucination_rate && s.hallucination_rate > 0.05 ? "bad" : "default"} />
        <StatCard label="Traces" value={formatNumber(s.traces.total)} hint={`${s.traces.source_breakdown.live} live · ${s.traces.source_breakdown.seeded_demo} seeded`} />
        <StatCard label="p95 trace latency" value={formatMs(s.traces.p95_ms)} />
        <StatCard label="Trace error rate" value={formatPercent(s.traces.error_rate)} tone={s.traces.error_rate && s.traces.error_rate > 0.1 ? "bad" : "default"} />
        <StatCard label="LLM requests" value={formatNumber(s.llm_requests)} />
        <StatCard label="Estimated cost" value={formatUsd(s.estimated_cost_usd)} hint={s.estimated_cost_usd === null ? "set AGENTLENS_PRICING to enable" : undefined} />
        <StatCard label="Regressions" value={formatNumber(s.regression_count)} tone={s.regression_count > 0 ? "bad" : "default"} />
        <StatCard label="Active alerts" value={formatNumber(s.active_alerts)} tone={s.active_alerts > 0 ? "bad" : "default"} />
      </div>

      <div className="mt-6 grid gap-6 lg:grid-cols-2">
        <section>
          <h2 className="mb-2 text-sm font-semibold text-slate-700">Recent experiments</h2>
          {s.recent_experiments.length === 0 ? (
            <EmptyState title="No experiments in this window" />
          ) : (
            <Table head={["Name", "Status", "Source", "Created"]} caption="Recent experiments">
              {s.recent_experiments.map((e) => (
                <tr key={e.id}>
                  <td className="td">
                    <Link className="text-indigo-700 hover:underline" href={`/experiments/${e.id}`}>
                      {e.name}
                    </Link>
                  </td>
                  <td className="td"><StatusBadge status={e.status} /></td>
                  <td className="td"><SourceBadge source={e.source} /></td>
                  <td className="td text-xs text-slate-500">{formatDate(e.created_at)}</td>
                </tr>
              ))}
            </Table>
          )}
        </section>
        <section>
          <h2 className="mb-2 text-sm font-semibold text-slate-700">Recent regressions</h2>
          {s.recent_regressions.length === 0 ? (
            <EmptyState title="No regression reports" hint="Reports are created when an experiment with a baseline completes." />
          ) : (
            <Table head={["Report", "Verdict", "Severity", "Candidate"]} caption="Recent regressions">
              {s.recent_regressions.map((r) => (
                <tr key={r.id}>
                  <td className="td"><IdLink href={`/regressions/${r.id}`} id={r.id} /></td>
                  <td className="td"><StatusBadge status={r.verdict} /></td>
                  <td className="td"><StatusBadge status={r.severity} /></td>
                  <td className="td"><IdLink href={`/experiments/${r.candidate_experiment_id}`} id={r.candidate_experiment_id} /></td>
                </tr>
              ))}
            </Table>
          )}
        </section>
      </div>
    </>
  );
}
