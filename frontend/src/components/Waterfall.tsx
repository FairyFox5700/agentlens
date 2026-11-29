"use client";

import { useState } from "react";
import { formatMs } from "@/lib/format";
import { pathTo, waterfallRows, buildSpanTree, type SpanNode } from "@/lib/spans";
import type { RootCause, Span } from "@/lib/types";
import { Badge, JsonBlock } from "./ui";

const KIND_COLOR: Record<string, string> = {
  workflow: "bg-slate-500",
  agent: "bg-indigo-500",
  llm: "bg-sky-500",
  tool: "bg-emerald-500",
  retriever: "bg-amber-500",
  embedding: "bg-teal-500",
  human_approval: "bg-fuchsia-500",
  other: "bg-slate-400",
};

export function spanLabel(s: Span): string {
  return s.tool_name ?? s.model_name ?? s.agent_name ?? s.name;
}

export function Waterfall({
  spans,
  durationMs,
  rootCause,
  selected,
  onSelect,
}: {
  spans: Span[];
  durationMs: number;
  rootCause: RootCause | null;
  selected: string | null;
  onSelect: (id: string) => void;
}) {
  const rows = waterfallRows(spans, durationMs);
  const failurePath = new Set(rootCause ? pathTo(spans, rootCause.span_id) : []);
  return (
    <div className="card p-3" data-testid="waterfall">
      <div className="mb-2 flex justify-between text-xs text-slate-500">
        <span>0 ms</span>
        <span>{formatMs(durationMs)}</span>
      </div>
      <ul className="space-y-1">
        {rows.map(({ span, depth, leftPct, widthPct }) => {
          const isErr = span.status === "error";
          const isSel = selected === span.span_id;
          return (
            <li key={span.span_id}>
              <button
                type="button"
                onClick={() => onSelect(span.span_id)}
                aria-pressed={isSel}
                data-testid="waterfall-row"
                data-span-id={span.span_id}
                className={`grid w-full grid-cols-[minmax(10rem,18rem)_1fr_5rem] items-center gap-2 rounded px-1 py-0.5 text-left text-xs hover:bg-slate-50 ${
                  isSel ? "bg-indigo-50" : failurePath.has(span.span_id) ? "bg-red-50/60" : ""
                }`}
              >
                <span className="truncate" style={{ paddingLeft: `${depth * 12}px` }} title={span.name}>
                  <span className="font-medium">{spanLabel(span)}</span>
                  <span className="ml-1 text-slate-400">{span.kind}</span>
                </span>
                <span className="relative h-4 rounded bg-slate-100" aria-hidden>
                  <span
                    className={`absolute top-0 h-4 rounded ${isErr ? "bg-red-500" : (KIND_COLOR[span.kind] ?? KIND_COLOR.other)}`}
                    style={{ left: `${leftPct}%`, width: `${widthPct}%` }}
                  />
                </span>
                <span className="text-right tabular-nums text-slate-600">{formatMs(span.duration_ms)}</span>
              </button>
            </li>
          );
        })}
      </ul>
    </div>
  );
}

function TreeNode({ node, selected, onSelect, failure }: { node: SpanNode; selected: string | null; onSelect: (id: string) => void; failure: Set<string> }) {
  const s = node.span;
  return (
    <li>
      <button
        type="button"
        onClick={() => onSelect(s.span_id)}
        data-testid="tree-node"
        data-span-id={s.span_id}
        className={`flex w-full items-center gap-2 rounded px-1 py-0.5 text-left text-sm hover:bg-slate-50 ${
          selected === s.span_id ? "bg-indigo-50" : failure.has(s.span_id) ? "bg-red-50/60" : ""
        }`}
      >
        <Badge tone={s.status === "error" ? "red" : "slate"}>{s.kind}</Badge>
        <span className="font-medium">{spanLabel(s)}</span>
        <span className="text-xs text-slate-500">{formatMs(s.duration_ms)}</span>
        {s.retry_count > 0 ? <span className="text-xs text-amber-700">retries: {s.retry_count}</span> : null}
        {s.error_type ? <span className="text-xs text-red-700">{s.error_type}</span> : null}
      </button>
      {node.children.length ? (
        <ul className="ml-4 border-l border-slate-200 pl-2">
          {node.children.map((c) => (
            <TreeNode key={c.span.span_id} node={c} selected={selected} onSelect={onSelect} failure={failure} />
          ))}
        </ul>
      ) : null}
    </li>
  );
}

export function SpanTree({ spans, rootCause, selected, onSelect }: { spans: Span[]; rootCause: RootCause | null; selected: string | null; onSelect: (id: string) => void }) {
  const failure = new Set(rootCause ? pathTo(spans, rootCause.span_id) : []);
  return (
    <ul className="card p-3" data-testid="span-tree">
      {buildSpanTree(spans).map((n) => (
        <TreeNode key={n.span.span_id} node={n} selected={selected} onSelect={onSelect} failure={failure} />
      ))}
    </ul>
  );
}

export function SpanDetails({ span }: { span: Span | undefined }) {
  const [showAttrs, setShowAttrs] = useState(false);
  if (!span) return <div className="card p-4 text-sm text-slate-500">Select a span to inspect it.</div>;
  const rows: [string, React.ReactNode][] = [
    ["Name", span.name],
    ["Kind", span.kind],
    ["Status", span.status],
    ["Offset / duration", `${formatMs(span.start_offset_ms)} / ${formatMs(span.duration_ms)}`],
    ["Agent", span.agent_name ?? "—"],
    ["Tool", span.tool_name ?? "—"],
    ["Model", span.model_name ? `${span.model_provider ?? "?"} / ${span.model_name}` : "—"],
    ["Tokens in/out", `${span.input_tokens} / ${span.output_tokens}`],
    ["Retries", span.retry_count],
    ["Error type", span.error_type ?? "—"],
    ["Cost estimate", span.cost_estimate === null ? "not reported" : `$${span.cost_estimate}`],
  ];
  return (
    <div className="card p-4" data-testid="span-details">
      <dl className="grid grid-cols-[8rem_1fr] gap-x-3 gap-y-1 text-sm">
        {rows.map(([k, v]) => (
          <div key={k} className="contents">
            <dt className="text-slate-500">{k}</dt>
            <dd className="break-all">{v}</dd>
          </div>
        ))}
      </dl>
      {span.status_message ? <p className="mt-2 text-sm text-red-700">{span.status_message}</p> : null}
      {span.events.length ? (
        <div className="mt-3">
          <div className="text-xs font-semibold uppercase text-slate-500">Events</div>
          <JsonBlock value={span.events} label="span events" />
        </div>
      ) : null}
      <button type="button" className="btn mt-3" onClick={() => setShowAttrs((v) => !v)}>
        {showAttrs ? "Hide" : "Show"} attributes
      </button>
      {showAttrs ? <JsonBlock value={span.attributes} label="span attributes" /> : null}
    </div>
  );
}
