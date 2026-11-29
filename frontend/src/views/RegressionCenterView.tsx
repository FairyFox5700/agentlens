"use client";

import Link from "next/link";
import { useState } from "react";
import { SourceBadge } from "@/components/SourceBadge";
import { EmptyState, IdLink, PageHeader, Pagination, Resource, StatusBadge, Table } from "@/components/ui";
import { api } from "@/lib/api";
import { formatDate } from "@/lib/format";
import type { Page, RegressionSummary } from "@/lib/types";
import { useResource } from "@/lib/useResource";

const LIMIT = 25;

export function RegressionCenterView() {
  const [offset, setOffset] = useState(0);
  const [verdict, setVerdict] = useState("");
  const state = useResource<Page<RegressionSummary>>(`regressions:${offset}:${verdict}`, (s) => api.get("/regressions", { limit: LIMIT, offset, verdict }, s));
  return (
    <>
      <PageHeader
        title="Regression center"
        subtitle="Reports are generated when an experiment that has a baseline completes. Thresholds and significance tests are listed in docs/METRICS.md."
        actions={
          <select aria-label="Filter by verdict" className="input" value={verdict} onChange={(e) => { setVerdict(e.target.value); setOffset(0); }}>
            <option value="">All verdicts</option>
            <option value="regression">Regression</option>
            <option value="improvement">Improvement</option>
            <option value="no_change">No change</option>
            <option value="inconclusive">Inconclusive</option>
          </select>
        }
      />
      <Resource state={state} isEmpty={(p) => p.total === 0} empty={<EmptyState title="No regression reports" hint="Run a candidate experiment with baseline_experiment_id set on the same dataset version." />}>
        {(p) => (
          <>
            <Table head={["Report", "Verdict", "Severity", "Source", "Candidate", "Baseline", "Created"]} caption="Regression reports">
              {p.items.map((r) => (
                <tr key={r.id}>
                  <td className="td"><Link className="font-mono text-xs text-indigo-700 hover:underline" href={`/regressions/${r.id}`}>{r.id.slice(0, 8)}</Link></td>
                  <td className="td"><StatusBadge status={r.verdict} /></td>
                  <td className="td"><StatusBadge status={r.severity} /></td>
                  <td className="td"><SourceBadge source={r.source} /></td>
                  <td className="td"><IdLink href={`/experiments/${r.candidate_experiment_id}`} id={r.candidate_experiment_id} /></td>
                  <td className="td"><IdLink href={`/experiments/${r.baseline_experiment_id}`} id={r.baseline_experiment_id} /></td>
                  <td className="td text-xs text-slate-500">{formatDate(r.created_at)}</td>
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
