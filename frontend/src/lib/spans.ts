import type { Span } from "./types";

export interface SpanNode {
  span: Span;
  depth: number;
  children: SpanNode[];
}

export interface WaterfallRow {
  span: Span;
  depth: number;
  /** left edge as a percentage of the trace duration, clamped to [0, 100] */
  leftPct: number;
  /** width as a percentage of the trace duration; at least `MIN_WIDTH_PCT` so instant spans stay visible */
  widthPct: number;
}

export const MIN_WIDTH_PCT = 0.5;

const byStart = (a: Span, b: Span) => a.start_offset_ms - b.start_offset_ms || a.span_id.localeCompare(b.span_id);

/** Build the span tree. Spans whose parent is absent (out-of-order ingestion) become roots. Cycle-safe. */
export function buildSpanTree(spans: readonly Span[]): SpanNode[] {
  const ids = new Set(spans.map((s) => s.span_id));
  const childrenOf = new Map<string, Span[]>();
  const roots: Span[] = [];
  for (const s of spans) {
    if (s.parent_span_id && ids.has(s.parent_span_id) && s.parent_span_id !== s.span_id) {
      const list = childrenOf.get(s.parent_span_id) ?? [];
      list.push(s);
      childrenOf.set(s.parent_span_id, list);
    } else {
      roots.push(s);
    }
  }
  const seen = new Set<string>();
  const build = (s: Span, depth: number): SpanNode => {
    seen.add(s.span_id);
    const kids = (childrenOf.get(s.span_id) ?? []).filter((k) => !seen.has(k.span_id)).sort(byStart);
    return { span: s, depth, children: kids.map((k) => build(k, depth + 1)) };
  };
  return roots.sort(byStart).map((r) => build(r, 0));
}

export function flattenTree(nodes: readonly SpanNode[]): SpanNode[] {
  const out: SpanNode[] = [];
  const walk = (n: SpanNode) => {
    out.push(n);
    n.children.forEach(walk);
  };
  nodes.forEach(walk);
  return out;
}

export function traceExtentMs(spans: readonly Span[], traceDurationMs?: number): number {
  const end = spans.reduce((m, s) => Math.max(m, s.start_offset_ms + s.duration_ms), 0);
  return Math.max(end, traceDurationMs ?? 0, 1);
}

export function waterfallRows(spans: readonly Span[], traceDurationMs?: number): WaterfallRow[] {
  const total = traceExtentMs(spans, traceDurationMs);
  return flattenTree(buildSpanTree(spans)).map(({ span, depth }) => {
    const leftPct = Math.min(100 - MIN_WIDTH_PCT, Math.max(0, (span.start_offset_ms / total) * 100));
    const widthPct = Math.min(100 - leftPct, Math.max(MIN_WIDTH_PCT, (span.duration_ms / total) * 100));
    return { span, depth, leftPct, widthPct };
  });
}

/** Ancestors from root to the span (inclusive); used to highlight the failure path. */
export function pathTo(spans: readonly Span[], spanId: string): string[] {
  const byId = new Map(spans.map((s) => [s.span_id, s]));
  const path: string[] = [];
  let cur = byId.get(spanId);
  const guard = new Set<string>();
  while (cur && !guard.has(cur.span_id)) {
    guard.add(cur.span_id);
    path.unshift(cur.span_id);
    cur = cur.parent_span_id ? byId.get(cur.parent_span_id) : undefined;
  }
  return path;
}
