"use client";

import { useState } from "react";
import { SourceBadge } from "@/components/SourceBadge";
import { EmptyState, Field, JsonBlock, PageHeader, Pagination, Resource, Table } from "@/components/ui";
import { api } from "@/lib/api";
import { formatDate, shortId } from "@/lib/format";
import type { Dataset, DatasetVersion, Page, TestCase } from "@/lib/types";
import { useResource } from "@/lib/useResource";

const LIMIT = 20;

export function DatasetDetailView({ id }: { id: string }) {
  const ds = useResource<Dataset>(`dataset:${id}`, (s) => api.get(`/datasets/${id}`, undefined, s));
  const versions = useResource<Page<DatasetVersion>>(`dataset:${id}:versions`, (s) => api.get(`/datasets/${id}/versions`, undefined, s));
  return (
    <>
      <PageHeader title={ds.data?.name ?? "Dataset"} subtitle={ds.data?.description || undefined} actions={ds.data ? <SourceBadge source={ds.data.source} /> : null} />
      <Resource state={ds}>
        {(d) => (
          <div className="space-y-6">
            <dl className="card grid grid-cols-2 gap-4 p-4 md:grid-cols-4">
              <Field label="Type">{d.application_type.toUpperCase()}</Field>
              <Field label="Latest version">v{d.latest_version}</Field>
              <Field label="Cases (latest)">{d.case_count}</Field>
              <Field label="Created">{formatDate(d.created_at)}</Field>
            </dl>
            <section>
              <h2 className="mb-2 text-sm font-semibold text-slate-700">Versions</h2>
              <Resource state={versions}>
                {(v) => (
                  <Table head={["Version", "Cases", "Content hash", "Note", "Created"]} caption="Dataset versions">
                    {v.items.map((x) => (
                      <tr key={x.id}>
                        <td className="td">v{x.version}{x.parent_version ? <span className="text-xs text-slate-400"> (from v{x.parent_version})</span> : null}</td>
                        <td className="td tabular-nums">{x.case_count}</td>
                        <td className="td font-mono text-xs" title={x.content_hash}>{shortId(x.content_hash, 12)}</td>
                        <td className="td">{x.note || "—"}</td>
                        <td className="td text-xs text-slate-500">{formatDate(x.created_at)}</td>
                      </tr>
                    ))}
                  </Table>
                )}
              </Resource>
            </section>
            <Cases id={id} version={d.latest_version} />
          </div>
        )}
      </Resource>
    </>
  );
}

function Cases({ id, version }: { id: string; version: number }) {
  const [offset, setOffset] = useState(0);
  const [tag, setTag] = useState("");
  const state = useResource<Page<TestCase>>(`cases:${id}:${version}:${offset}:${tag}`, (s) =>
    api.get(`/datasets/${id}/versions/${version}/cases`, { limit: LIMIT, offset, tag }, s),
  );
  return (
    <section>
      <div className="mb-2 flex items-center justify-between">
        <h2 className="text-sm font-semibold text-slate-700">Cases (v{version})</h2>
        <input aria-label="Filter by tag" className="input" placeholder="filter by tag" value={tag} onChange={(e) => { setTag(e.target.value.trim()); setOffset(0); }} />
      </div>
      <Resource state={state} isEmpty={(p) => p.total === 0} empty={<EmptyState title="No cases match" />}>
        {(p) => (
          <>
            <Table head={["Case", "Tags", "Input", "Expected"]} caption="Test cases">
              {p.items.map((c) => (
                <tr key={c.id}>
                  <td className="td font-mono text-xs">{c.id}</td>
                  <td className="td text-xs">{c.tags.join(", ") || "—"}</td>
                  <td className="td"><JsonBlock value={c.input} /></td>
                  <td className="td"><JsonBlock value={{ output: c.expected_output, documents: c.expected_documents, tools: c.expected_tool_calls }} /></td>
                </tr>
              ))}
            </Table>
            <Pagination total={p.total} limit={LIMIT} offset={offset} onChange={setOffset} />
          </>
        )}
      </Resource>
    </section>
  );
}
