"use client";

import Link from "next/link";
import { useEffect, useState } from "react";
import { MetricsTable } from "@/components/MetricsTable";
import { SourceBadge, SourceBanner } from "@/components/SourceBadge";
import { EmptyState, ErrorState, Field, IdLink, PageHeader, Pagination, Resource, StatusBadge, Table, JsonBlock } from "@/components/ui";
import { ApiError, api, toApiError } from "@/lib/api";
import { formatDate, formatMs, formatScore } from "@/lib/format";
import type { EvaluationResult, Experiment, Page } from "@/lib/types";
import { useResource } from "@/lib/useResource";

const LIMIT = 25;
const POLL_MS = 2000;
export const isActiveStatus = (s: string) => s === "queued" || s === "running";

export function ExperimentDetailView({ id }: { id: string }) {
  const state = useResource<Experiment>(`experiment:${id}`, (s) => api.get(`/experiments/${id}`, undefined, s));
  const status = state.data?.status;
  const { reload } = state;
  useEffect(() => {
    if (!status || !isActiveStatus(status)) return;
    const t = setInterval(reload, POLL_MS);
    return () => clearInterval(t);
  }, [status, reload]);

  const [actionError, setActionError] = useState<ApiError | null>(null);
  const act = async (path: string) => {
    setActionError(null);
    try {
      await api.post(`/experiments/${id}/${path}`);
      reload();
    } catch (e) {
      setActionError(toApiError(e));
    }
  };

  const e = state.data;
  return (
    <>
      <PageHeader
        title={e?.name ?? "Experiment"}
        subtitle={e ? <span className="inline-flex items-center gap-2"><StatusBadge status={e.status} /><SourceBadge source={e.source} /></span> : undefined}
        actions={
          e ? (
            <>
              {e.status === "created" ? <button type="button" className="btn-primary" onClick={() => act("run")}>Run</button> : null}
              {isActiveStatus(e.status) ? <button type="button" className="btn" onClick={() => act("cancel")}>Cancel</button> : null}
              {e.status === "completed" && e.failed_cases > 0 ? <button type="button" className="btn" onClick={() => act("retry-failed")}>Retry failed cases</button> : null}
              {e.baseline_experiment_id ? <Link href={`/experiments/${e.id}/compare`} className="btn">Compare to baseline</Link> : null}
            </>
          ) : null
        }
      />
      {actionError ? <div className="mb-4"><ErrorState error={actionError} /></div> : null}
      <Resource state={state} loadingLabel="Loading experiment…">
        {(x) => (
          <div className="space-y-6">
            <SourceBanner source={x.source} />
            {x.partial ? <div role="note" className="rounded-md border border-amber-200 bg-amber-50 px-3 py-2 text-sm text-amber-900">Partial run: aggregates cover only the {x.completed_cases} completed cases.</div> : null}
            {x.error ? <div role="alert" className="rounded-md border border-red-200 bg-red-50 px-3 py-2 text-sm text-red-800">{x.error}</div> : null}
            <dl className="card grid grid-cols-2 gap-4 p-4 md:grid-cols-4">
              <Field label="Application type">{x.application_type.toUpperCase()}</Field>
              <Field label="Dataset">
                <Link className="text-indigo-700 hover:underline" href={`/datasets/${x.dataset_id}`}>v{x.dataset_version}</Link>
              </Field>
              <Field label="Progress">{x.completed_cases}/{x.total_cases} ({x.failed_cases} failed)</Field>
              <Field label="Attempts">{x.attempts}</Field>
              <Field label="Started">{formatDate(x.started_at)}</Field>
              <Field label="Finished">{formatDate(x.finished_at)}</Field>
              <Field label="Baseline"><IdLink href={x.baseline_experiment_id ? `/experiments/${x.baseline_experiment_id}` : ""} id={x.baseline_experiment_id} /></Field>
              <Field label="Results digest"><span className="font-mono text-xs">{x.results_digest ? x.results_digest.slice(0, 16) : "—"}</span></Field>
            </dl>
            <section>
              <h2 className="mb-2 text-sm font-semibold text-slate-700">Metrics</h2>
              {x.metrics.length === 0 ? <EmptyState title="No metrics yet" hint="Metrics are computed when the run finishes." /> : <MetricsTable metrics={x.metrics} />}
            </section>
            <section>
              <h2 className="mb-2 text-sm font-semibold text-slate-700">Configuration</h2>
              <div className="grid gap-3 md:grid-cols-3">
                <JsonBlock value={x.app_config} label="application config" />
                <JsonBlock value={x.eval_config} label="evaluation config" />
                <JsonBlock value={x.run_config} label="run config" />
              </div>
            </section>
            <Results id={id} refreshKey={`${x.status}:${x.completed_cases}`} />
          </div>
        )}
      </Resource>
    </>
  );
}

function Results({ id, refreshKey }: { id: string; refreshKey: string }) {
  const [offset, setOffset] = useState(0);
  const [filter, setFilter] = useState<"" | "true" | "false">("");
  const [openCase, setOpenCase] = useState<string | null>(null);
  const state = useResource<Page<EvaluationResult>>(`results:${id}:${offset}:${filter}:${refreshKey}`, (s) =>
    api.get(`/experiments/${id}/results`, { limit: LIMIT, offset, passed: filter }, s),
  );
  return (
    <section>
      <div className="mb-2 flex items-center justify-between">
        <h2 className="text-sm font-semibold text-slate-700">Per-case results</h2>
        <select aria-label="Filter results" className="input" value={filter} onChange={(e) => { setFilter(e.target.value as "" | "true" | "false"); setOffset(0); }}>
          <option value="">All cases</option>
          <option value="false">Failed only</option>
          <option value="true">Passed only</option>
        </select>
      </div>
      <Resource state={state} isEmpty={(p) => p.total === 0} empty={<EmptyState title="No results" hint="Results appear as cases finish executing." />}>
        {(p) => (
          <>
            <Table head={["Case", "Result", "Latency", "Tokens in/out", "Retries", "Scores", "Trace"]} caption="Case results">
              {p.items.map((r) => (
                <ResultRow key={r.case_id} r={r} open={openCase === r.case_id} toggle={() => setOpenCase(openCase === r.case_id ? null : r.case_id)} />
              ))}
            </Table>
            <Pagination total={p.total} limit={LIMIT} offset={offset} onChange={setOffset} />
          </>
        )}
      </Resource>
    </section>
  );
}

function ResultRow({ r, open, toggle }: { r: EvaluationResult; open: boolean; toggle: () => void }) {
  const scoreEntries = Object.entries(r.scores);
  return (
    <>
      <tr data-testid="result-row">
        <td className="td font-mono text-xs">
          <button type="button" className="text-indigo-700 hover:underline" onClick={toggle} aria-expanded={open}>{r.case_id}</button>
        </td>
        <td className="td">
          <StatusBadge status={r.status === "ok" ? (r.passed ? "completed" : "failed") : r.status} />
          <span className="ml-1 text-xs text-slate-500">{r.status === "ok" ? (r.passed ? "passed" : "failed") : r.status}</span>
        </td>
        <td className="td tabular-nums">{formatMs(r.latency_ms)}</td>
        <td className="td tabular-nums">{r.input_tokens}/{r.output_tokens}</td>
        <td className="td tabular-nums">{r.retries}</td>
        <td className="td text-xs">
          {scoreEntries.slice(0, 3).map(([k, v]) => (
            <span key={k} className={`mr-2 ${v.passed === false ? "text-red-700" : "text-slate-600"}`}>{k}: {formatScore(v.score, 2)}</span>
          ))}
        </td>
        <td className="td"><IdLink href={r.trace_id ? `/traces/${r.trace_id}` : ""} id={r.trace_id} /></td>
      </tr>
      {open ? (
        <tr>
          <td colSpan={7} className="bg-slate-50 px-3 py-3">
            {r.error ? <p className="mb-2 text-sm text-red-700">{r.error}</p> : null}
            <div className="grid gap-3 md:grid-cols-2">
              <JsonBlock value={r.output} label="output" />
              <JsonBlock value={r.scores} label="scores with reasoning and evidence" />
            </div>
          </td>
        </tr>
      ) : null}
    </>
  );
}
