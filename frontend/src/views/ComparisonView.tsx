"use client";

import Link from "next/link";
import { useState } from "react";
import { EmptyState, ErrorState, Field, IdLink, PageHeader, Resource, StatusBadge, Table } from "@/components/ui";
import { api } from "@/lib/api";
import { formatDelta, formatPercent, formatScore } from "@/lib/format";
import type { Experiment, Page, RegressionReport } from "@/lib/types";
import { useResource } from "@/lib/useResource";

export function ComparisonView({ id }: { id: string }) {
  const [baselineInput, setBaselineInput] = useState("");
  const [baseline, setBaseline] = useState("");
  const exp = useResource<Experiment>(`experiment:${id}`, (s) => api.get(`/experiments/${id}`, undefined, s));
  const report = useResource<RegressionReport>(`comparison:${id}:${baseline}`, (s) => api.get(`/experiments/${id}/comparison`, { baseline_id: baseline }, s));
  const candidates = useResource<Page<Experiment>>(`experiments:peers:${exp.data?.dataset_id ?? "none"}`, (s) =>
    api.get("/experiments", { limit: 100, status: "completed" }, s),
  );
  const peers = (candidates.data?.items ?? []).filter((e) => e.id !== id && e.dataset_id === exp.data?.dataset_id && e.dataset_version === exp.data?.dataset_version);

  return (
    <>
      <PageHeader
        title="Experiment comparison"
        subtitle={exp.data ? <>Candidate: <Link className="text-indigo-700 hover:underline" href={`/experiments/${id}`}>{exp.data.name}</Link></> : undefined}
        actions={
          <form className="flex items-center gap-2" onSubmit={(e) => { e.preventDefault(); setBaseline(baselineInput); }}>
            <label className="sr-only" htmlFor="baseline">Baseline experiment</label>
            <select id="baseline" className="input" value={baselineInput} onChange={(e) => setBaselineInput(e.target.value)}>
              <option value="">Recorded baseline</option>
              {peers.map((p) => <option key={p.id} value={p.id}>{p.name}</option>)}
            </select>
            <button type="submit" className="btn">Compare</button>
          </form>
        }
      />
      {report.error ? (
        report.error.status === 400 ? (
          <EmptyState title="No baseline selected" hint="This experiment has no recorded baseline. Pick a completed experiment on the same dataset version above." />
        ) : report.error.code === "dataset_mismatch" || report.error.code === "experiment_not_completed" || report.error.code === "type_mismatch" ? (
          <div role="alert" className="card border-amber-200 bg-amber-50 p-6 text-sm text-amber-900">
            <p className="font-semibold">These experiments cannot be compared</p>
            <p className="mt-1">{report.error.message}</p>
          </div>
        ) : (
          <ErrorState error={report.error} onRetry={report.reload} />
        )
      ) : (
        <Resource state={report} loadingLabel="Computing comparison…">{(r) => <ReportBody r={r} />}</Resource>
      )}
    </>
  );
}

export function ReportBody({ r }: { r: RegressionReport }) {
  const asList = (v: string[] | string) => (Array.isArray(v) ? v : v ? [v] : []);
  const configRows = Object.entries(r.config_diff ?? {}).flatMap(([section, diffs]) => {
    if (Array.isArray(diffs) && diffs.length === 2) return [{ section, k: "seed", a: diffs[0], b: diffs[1] }];
    if (!diffs || typeof diffs !== "object") return [];
    return Object.entries(diffs).flatMap(([k, diff]) => {
      if (!Array.isArray(diff) || diff.length !== 2) return [];
      return [{ section, k, a: diff[0], b: diff[1] }];
    });
  });
  return (
    <div className="space-y-6">
      <div className="card p-4" data-testid="verdict">
        <div className="flex flex-wrap items-center gap-3">
          <StatusBadge status={r.verdict} />
          <StatusBadge status={r.severity} />
          <span className="text-sm text-slate-700">{r.verdict_reason}</span>
        </div>
        <dl className="mt-4 grid grid-cols-2 gap-4 md:grid-cols-5">
          <Field label="Baseline n">{r.sample_sizes.baseline}</Field>
          <Field label="Candidate n">{r.sample_sizes.candidate}</Field>
          <Field label="Pass → fail">{r.flips.pass_to_fail}</Field>
          <Field label="Fail → pass">{r.flips.fail_to_pass}</Field>
          <Field label="Unchanged">{r.flips.unchanged}</Field>
        </dl>
      </div>

      <section>
        <h2 className="mb-2 text-sm font-semibold text-slate-700">Metric comparison</h2>
        <Table head={["Metric", "Baseline", "Candidate", "Δ", "Relative", "Status", "Significance"]} caption="Metric comparison">
          {r.metrics.map((m) => (
            <tr key={m.metric} data-testid="comparison-row">
              <td className="td font-mono text-xs">{m.metric} <span className="text-slate-400">({m.direction} better)</span></td>
              <td className="td tabular-nums">{formatScore(m.baseline)}</td>
              <td className="td tabular-nums">{formatScore(m.candidate)}</td>
              <td className="td tabular-nums">{formatDelta(m.delta)}</td>
              <td className="td tabular-nums">{m.relative_change === null ? "—" : formatPercent(m.relative_change)}</td>
              <td className="td"><StatusBadge status={m.status} /></td>
              <td className="td text-xs">
                {m.p_value === null ? <span className="text-slate-500">not tested (too few samples)</span> : <>p = {m.p_value.toExponential(2)} {m.significant ? <strong className="text-red-700">significant</strong> : <span className="text-slate-500">not significant</span>}</>}
              </td>
            </tr>
          ))}
        </Table>
      </section>

      {asList(r.potential_explanation).length || asList(r.recommended_investigation).length ? (
        <section className="grid gap-4 md:grid-cols-2">
          <div className="card p-4">
            <h2 className="mb-2 text-sm font-semibold text-slate-700">Potential explanation</h2>
            <ul className="list-disc pl-5 text-sm">{asList(r.potential_explanation).map((t, i) => <li key={i}>{t}</li>)}</ul>
          </div>
          <div className="card p-4">
            <h2 className="mb-2 text-sm font-semibold text-slate-700">Recommended investigation</h2>
            <ul className="list-disc pl-5 text-sm">{asList(r.recommended_investigation).map((t, i) => <li key={i}>{t}</li>)}</ul>
          </div>
        </section>
      ) : null}

      <section>
        <h2 className="mb-2 text-sm font-semibold text-slate-700">Affected cases ({r.affected_cases.length})</h2>
        {r.affected_cases.length === 0 ? <EmptyState title="No cases flipped from pass to fail" /> : (
          <Table head={["Case", "Baseline", "Candidate", "Baseline trace", "Candidate trace"]} caption="Affected cases">
            {r.affected_cases.map((a) => (
              <tr key={a.case_id}>
                <td className="td font-mono text-xs">{a.case_id}</td>
                <td className="td">{a.baseline_passed ? "pass" : "fail"}</td>
                <td className="td">{a.candidate_passed ? "pass" : "fail"}</td>
                <td className="td"><IdLink href={`/traces/${a.baseline_trace_id ?? ""}`} id={a.baseline_trace_id} /></td>
                <td className="td"><IdLink href={`/traces/${a.candidate_trace_id ?? ""}`} id={a.candidate_trace_id} /></td>
              </tr>
            ))}
          </Table>
        )}
      </section>

      {configRows.length ? (
        <section>
          <h2 className="mb-2 text-sm font-semibold text-slate-700">Configuration differences</h2>
          <Table head={["Section", "Key", "Baseline", "Candidate"]} caption="Configuration diff">
            {configRows.map((c) => (
              <tr key={`${c.section}.${c.k}`}>
                <td className="td text-xs">{c.section}</td>
                <td className="td font-mono text-xs">{c.k}</td>
                <td className="td font-mono text-xs">{JSON.stringify(c.a)}</td>
                <td className="td font-mono text-xs">{JSON.stringify(c.b)}</td>
              </tr>
            ))}
          </Table>
        </section>
      ) : null}
    </div>
  );
}
