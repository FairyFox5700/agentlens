"use client";

import Link from "next/link";
import { useState } from "react";
import { SourceBadge } from "@/components/SourceBadge";
import { SpanDetails, SpanTree, Waterfall, spanLabel } from "@/components/Waterfall";
import { EmptyState, Field, PageHeader, Resource, StatusBadge } from "@/components/ui";
import { api } from "@/lib/api";
import { formatMs } from "@/lib/format";
import type { TraceDetail } from "@/lib/types";
import { useResource } from "@/lib/useResource";

export function TraceDetailView({ id }: { id: string }) {
  const state = useResource<TraceDetail>(`trace:${id}`, (s) => api.get(`/traces/${id}`, undefined, s));
  return (
    <>
      <PageHeader
        title={state.data?.name || "Trace"}
        subtitle={<span className="font-mono text-xs">{id}</span>}
        actions={state.data ? <><StatusBadge status={state.data.status} /><SourceBadge source={state.data.source} /></> : null}
      />
      <Resource state={state} loadingLabel="Loading trace…">{(t) => <TraceBody t={t} />}</Resource>
    </>
  );
}

export function TraceBody({ t }: { t: TraceDetail }) {
  const [view, setView] = useState<"waterfall" | "tree">("waterfall");
  const [selected, setSelected] = useState<string | null>(t.root_cause?.span_id ?? null);
  const span = t.spans.find((s) => s.span_id === selected);
  const rc = t.root_cause;
  const rcSpan = rc ? t.spans.find((s) => s.span_id === rc.span_id) : undefined;
  return (
    <div className="space-y-4">
      {rc ? (
        <div role="alert" data-testid="root-cause" className="rounded-md border border-red-200 bg-red-50 p-3 text-sm text-red-900">
          <strong>Likely root cause:</strong>{" "}
          {rc.tool_name ? `tool ${rc.tool_name}` : rcSpan ? spanLabel(rcSpan) : rc.span_id}
          {rc.error_type ? ` failed with ${rc.error_type}` : " failed"}
          {rc.agent_name ? ` (responsible agent: ${rc.agent_name})` : ""}.{" "}
          <button type="button" className="underline" onClick={() => setSelected(rc.span_id)}>Inspect span</button>
        </div>
      ) : null}
      <dl className="card grid grid-cols-2 gap-4 p-4 md:grid-cols-6">
        <Field label="Duration">{formatMs(t.duration_ms)}</Field>
        <Field label="Spans">{t.span_count}</Field>
        <Field label="Errors">{t.error_count}</Field>
        <Field label="Tokens in/out">{t.input_tokens}/{t.output_tokens}</Field>
        <Field label="Application">{t.application_id ?? "—"}</Field>
        <Field label="Workflow">{t.workflow_id ?? "—"}</Field>
      </dl>
      {t.evaluation ? (
        <div className="card p-3 text-sm" data-testid="trace-evaluation">
          Linked evaluation: <Link className="text-indigo-700 hover:underline" href={`/experiments/${t.evaluation.experiment_id}`}>experiment {t.evaluation.experiment_id.slice(0, 8)}</Link>, case{" "}
          <span className="font-mono text-xs">{t.evaluation.case_id}</span> — <StatusBadge status={t.evaluation.passed ? "completed" : "failed"} />
          <span className="ml-2 text-xs text-slate-500">
            {Object.entries(t.evaluation.scores).filter(([, v]) => v.passed === false).map(([k]) => k).join(", ")}
          </span>
        </div>
      ) : null}
      <div className="flex gap-2" role="tablist" aria-label="Trace view">
        {(["waterfall", "tree"] as const).map((v) => (
          <button key={v} type="button" role="tab" aria-selected={view === v} className={view === v ? "btn-primary" : "btn"} onClick={() => setView(v)}>
            {v === "waterfall" ? "Waterfall" : "Tree"}
          </button>
        ))}
      </div>
      {t.spans.length === 0 ? (
        <EmptyState title="This trace has no spans" />
      ) : (
        <div className="grid gap-4 lg:grid-cols-[2fr_1fr]">
          {view === "waterfall" ? (
            <Waterfall spans={t.spans} durationMs={t.duration_ms} rootCause={rc} selected={selected} onSelect={setSelected} />
          ) : (
            <SpanTree spans={t.spans} rootCause={rc} selected={selected} onSelect={setSelected} />
          )}
          <SpanDetails span={span} />
        </div>
      )}
    </div>
  );
}
