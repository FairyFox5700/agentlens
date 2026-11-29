"use client";

import Link from "next/link";
import { SourceBadge } from "@/components/SourceBadge";
import { PageHeader, Resource } from "@/components/ui";
import { api } from "@/lib/api";
import type { RegressionDetail } from "@/lib/types";
import { useResource } from "@/lib/useResource";
import { ReportBody } from "./ComparisonView";

export function RegressionDetailView({ id }: { id: string }) {
  const state = useResource<RegressionDetail>(`regression:${id}`, (s) => api.get(`/regressions/${id}`, undefined, s));
  const d = state.data;
  return (
    <>
      <PageHeader
        title="Regression report"
        subtitle={d ? <>Candidate <Link className="text-indigo-700 hover:underline" href={`/experiments/${d.candidate_experiment_id}`}>{d.candidate_experiment_id.slice(0, 8)}</Link> vs baseline <Link className="text-indigo-700 hover:underline" href={`/experiments/${d.baseline_experiment_id}`}>{d.baseline_experiment_id.slice(0, 8)}</Link></> : undefined}
        actions={d ? <SourceBadge source={d.source} /> : null}
      />
      <Resource state={state}>{(r) => <ReportBody r={r.report} />}</Resource>
    </>
  );
}
