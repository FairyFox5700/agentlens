"use client";

import Link from "next/link";
import { useState } from "react";
import { SourceBadge } from "@/components/SourceBadge";
import { EmptyState, PageHeader, Pagination, Resource, StatusBadge, Table } from "@/components/ui";
import { api } from "@/lib/api";
import { formatMs } from "@/lib/format";
import type { Page, TraceSummary } from "@/lib/types";
import { useResource } from "@/lib/useResource";

const LIMIT = 25;

interface Filters {
  status: string;
  application_id: string;
  agent: string;
  operation: string;
  min_duration_ms: string;
  trace_id: string;
}
const EMPTY: Filters = { status: "", application_id: "", agent: "", operation: "", min_duration_ms: "", trace_id: "" };

export function TracesView() {
  const [draft, setDraft] = useState<Filters>(EMPTY);
  const [filters, setFilters] = useState<Filters>(EMPTY);
  const [offset, setOffset] = useState(0);
  const state = useResource<Page<TraceSummary>>(`traces:${offset}:${JSON.stringify(filters)}`, (s) =>
    api.get("/traces", { limit: LIMIT, offset, ...filters }, s),
  );
  const set = (k: keyof Filters) => (e: React.ChangeEvent<HTMLInputElement | HTMLSelectElement>) => setDraft({ ...draft, [k]: e.target.value.trim() });
  const filtered = Object.values(filters).some(Boolean);
  return (
    <>
      <PageHeader title="Traces" subtitle="OpenTelemetry GenAI spans from experiment runs and live ingestion. Content is not captured unless enabled on the backend." />
      <form className="card mb-4 grid grid-cols-2 gap-3 p-3 md:grid-cols-4 lg:grid-cols-7" onSubmit={(e) => { e.preventDefault(); setOffset(0); setFilters(draft); }}>
        <select aria-label="Status" className="input" value={draft.status} onChange={set("status")}>
          <option value="">Any status</option>
          <option value="ok">ok</option>
          <option value="error">error</option>
        </select>
        <input aria-label="Application" className="input" placeholder="application id" value={draft.application_id} onChange={set("application_id")} />
        <input aria-label="Agent" className="input" placeholder="agent" value={draft.agent} onChange={set("agent")} />
        <input aria-label="Operation" className="input" placeholder="operation (chat, execute_tool…)" value={draft.operation} onChange={set("operation")} />
        <input aria-label="Minimum duration" className="input" type="number" min={0} placeholder="min ms" value={draft.min_duration_ms} onChange={set("min_duration_ms")} />
        <input aria-label="Trace id" className="input" placeholder="trace id" value={draft.trace_id} onChange={set("trace_id")} />
        <div className="flex gap-2">
          <button type="submit" className="btn-primary">Apply</button>
          <button type="button" className="btn" onClick={() => { setDraft(EMPTY); setFilters(EMPTY); setOffset(0); }}>Reset</button>
        </div>
      </form>
      <Resource
        state={state}
        isEmpty={(p) => p.total === 0}
        empty={<EmptyState title={filtered ? "No traces match these filters" : "No traces yet"} hint={filtered ? "Reset the filters to see all traces." : "Run an experiment or POST OTLP JSON to /v1/traces/ingest."} />}
      >
        {(p) => (
          <>
            <Table head={["Trace", "Name", "Status", "Source", "Duration", "Spans", "Errors", "Tokens in/out", "Application"]} caption="Traces">
              {p.items.map((t) => (
                <tr key={t.trace_id} data-testid="trace-row">
                  <td className="td"><Link className="font-mono text-xs text-indigo-700 hover:underline" href={`/traces/${t.trace_id}`}>{t.trace_id.slice(0, 12)}</Link></td>
                  <td className="td">{t.name || "—"}</td>
                  <td className="td"><StatusBadge status={t.status} /></td>
                  <td className="td"><SourceBadge source={t.source} /></td>
                  <td className="td tabular-nums">{formatMs(t.duration_ms)}</td>
                  <td className="td tabular-nums">{t.span_count}</td>
                  <td className="td tabular-nums">{t.error_count}</td>
                  <td className="td tabular-nums">{t.input_tokens}/{t.output_tokens}</td>
                  <td className="td text-xs">{t.application_id ?? "—"}</td>
                </tr>
              ))}
            </Table>
            <Pagination total={p.total} limit={LIMIT} offset={offset} onChange={setOffset} />
          </>
        )}
      </Resource>
    </>
  );
}
