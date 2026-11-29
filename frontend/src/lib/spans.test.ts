import { describe, expect, it } from "vitest";
import { span } from "@/test/fixtures";
import { MIN_WIDTH_PCT, buildSpanTree, flattenTree, pathTo, traceExtentMs, waterfallRows } from "./spans";

const spans = [
  span({ span_id: "c", parent_span_id: "a", start_offset_ms: 200, duration_ms: 100 }),
  span({ span_id: "a", start_offset_ms: 0, duration_ms: 1000 }),
  span({ span_id: "b", parent_span_id: "a", start_offset_ms: 100, duration_ms: 50 }),
  span({ span_id: "d", parent_span_id: "b", start_offset_ms: 110, duration_ms: 0 }),
];

describe("span tree", () => {
  it("nests by parent and orders siblings by start offset", () => {
    const tree = buildSpanTree(spans);
    expect(tree).toHaveLength(1);
    expect(tree[0]!.children.map((c) => c.span.span_id)).toEqual(["b", "c"]);
    expect(flattenTree(tree).map((n) => [n.span.span_id, n.depth])).toEqual([["a", 0], ["b", 1], ["d", 2], ["c", 1]]);
  });

  it("treats spans with a missing parent (out-of-order ingestion) as roots", () => {
    const tree = buildSpanTree([span({ span_id: "x", parent_span_id: "missing" }), span({ span_id: "y", start_offset_ms: 5 })]);
    expect(tree.map((n) => n.span.span_id)).toEqual(["x", "y"]);
  });

  it("does not loop forever on cycles", () => {
    const tree = buildSpanTree([span({ span_id: "p", parent_span_id: "q" }), span({ span_id: "q", parent_span_id: "p" }), span({ span_id: "self", parent_span_id: "self" })]);
    expect(flattenTree(tree).length).toBeLessThanOrEqual(3);
  });
});

describe("waterfall geometry", () => {
  it("scales offsets and widths to the trace duration", () => {
    const rows = waterfallRows(spans, 1000);
    const b = rows.find((r) => r.span.span_id === "b")!;
    expect(b.leftPct).toBeCloseTo(10);
    expect(b.widthPct).toBeCloseTo(5);
  });

  it("keeps zero-duration spans visible and never overflows 100%", () => {
    const rows = waterfallRows([span({ span_id: "z", start_offset_ms: 1000, duration_ms: 0 })], 1000);
    expect(rows[0]!.widthPct).toBeGreaterThan(0);
    expect(rows[0]!.leftPct + rows[0]!.widthPct).toBeLessThanOrEqual(100);
    expect(waterfallRows([span({ span_id: "q", duration_ms: 0 })], 0)[0]!.widthPct).toBeGreaterThanOrEqual(MIN_WIDTH_PCT);
  });

  it("uses the larger of span extent and reported duration", () => {
    expect(traceExtentMs(spans, 500)).toBe(1000);
    expect(traceExtentMs([], 0)).toBe(1);
  });
});

describe("pathTo", () => {
  it("returns root-to-span path", () => {
    expect(pathTo(spans, "d")).toEqual(["a", "b", "d"]);
    expect(pathTo(spans, "nope")).toEqual([]);
  });
});
