"use client";

import Link from "next/link";
import { useState } from "react";
import { SourceBadge } from "@/components/SourceBadge";
import { EmptyState, PageHeader, Pagination, Resource, StatusBadge, Table } from "@/components/ui";
import { api } from "@/lib/api";
import { formatDate } from "@/lib/format";
import type { Experiment, Page } from "@/lib/types";
import { useResource } from "@/lib/useResource";

const LIMIT = 25;

export function ExperimentsView() {
  const [offset, setOffset] = useState(0);
  const [status, setStatus] = useState("");
  const state = useResource<Page<Experiment>>(`experiments:${offset}:${status}`, (s) =>
    api.get("/experiments", { limit: LIMIT, offset, status }, s),
  );
  return (
    <>
      <PageHeader
        title="Experiments"
        subtitle="Each experiment pins a dataset version and a frozen application config."
        actions={
          <select aria-label="Filter by status" className="input" value={status} onChange={(e) => { setStatus(e.target.value); setOffset(0); }}>
            <option value="">All statuses</option>
            {["created", "queued", "running", "completed", "failed", "cancelled"].map((s) => (
              <option key={s} value={s}>{s}</option>
            ))}
          </select>
        }
      />
      <Resource state={state} isEmpty={(p) => p.total === 0} empty={<EmptyState title="No experiments" hint="Create one with POST /api/experiments and start it with POST /api/experiments/{id}/run." />}>
        {(p) => (
          <>
            <Table head={["Name", "Status", "Source", "Type", "Dataset", "Progress", "Baseline", "Created"]} caption="Experiments">
              {p.items.map((e) => (
                <tr key={e.id}>
                  <td className="td"><Link href={`/experiments/${e.id}`} className="font-medium text-indigo-700 hover:underline">{e.name}</Link></td>
                  <td className="td"><StatusBadge status={e.status} /></td>
                  <td className="td"><SourceBadge source={e.source} /></td>
                  <td className="td uppercase">{e.application_type}</td>
                  <td className="td tabular-nums">v{e.dataset_version}</td>
                  <td className="td tabular-nums">{e.completed_cases}/{e.total_cases}{e.failed_cases ? <span className="text-red-700"> ({e.failed_cases} failed)</span> : null}</td>
                  <td className="td">{e.baseline_experiment_id ? <Link className="text-indigo-700 hover:underline" href={`/experiments/${e.id}/compare`}>compare</Link> : "—"}</td>
                  <td className="td text-xs text-slate-500">{formatDate(e.created_at)}</td>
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
