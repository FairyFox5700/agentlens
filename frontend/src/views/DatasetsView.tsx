"use client";

import Link from "next/link";
import { useState } from "react";
import { SourceBadge } from "@/components/SourceBadge";
import { EmptyState, PageHeader, Pagination, Resource, Table } from "@/components/ui";
import { api } from "@/lib/api";
import { formatDate } from "@/lib/format";
import type { Dataset, Page } from "@/lib/types";
import { useResource } from "@/lib/useResource";

const LIMIT = 25;

export function DatasetsView() {
  const [offset, setOffset] = useState(0);
  const [type, setType] = useState("");
  const state = useResource<Page<Dataset>>(`datasets:${offset}:${type}`, (signal) =>
    api.get("/datasets", { limit: LIMIT, offset, application_type: type }, signal),
  );
  return (
    <>
      <PageHeader
        title="Datasets"
        subtitle="Immutable, content-hashed versions. Experiments pin an exact version."
        actions={
          <select aria-label="Filter by application type" className="input" value={type} onChange={(e) => { setType(e.target.value); setOffset(0); }}>
            <option value="">All types</option>
            <option value="llm">LLM</option>
            <option value="rag">RAG</option>
            <option value="agent">Agent</option>
          </select>
        }
      />
      <Resource
        state={state}
        isEmpty={(d) => d.total === 0}
        empty={<EmptyState title="No datasets" hint="Create one with POST /api/datasets or import a JSONL file." />}
      >
        {(d) => (
          <>
            <Table head={["Name", "Type", "Source", "Latest version", "Cases", "Created"]} caption="Datasets">
              {d.items.map((x) => (
                <tr key={x.id}>
                  <td className="td">
                    <Link href={`/datasets/${x.id}`} className="font-medium text-indigo-700 hover:underline">{x.name}</Link>
                    {x.description ? <div className="text-xs text-slate-500">{x.description}</div> : null}
                  </td>
                  <td className="td uppercase">{x.application_type}</td>
                  <td className="td"><SourceBadge source={x.source} /></td>
                  <td className="td tabular-nums">v{x.latest_version}</td>
                  <td className="td tabular-nums">{x.case_count}</td>
                  <td className="td text-xs text-slate-500">{formatDate(x.created_at)}</td>
                </tr>
              ))}
            </Table>
            <Pagination total={d.total} limit={LIMIT} offset={offset} onChange={setOffset} />
          </>
        )}
      </Resource>
    </>
  );
}
