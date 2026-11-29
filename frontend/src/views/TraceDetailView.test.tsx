import { fireEvent, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { errorResponse, jsonResponse, mockFetch, trace } from "@/test/fixtures";
import { TraceDetailView } from "./TraceDetailView";

afterEach(() => vi.unstubAllGlobals());

describe("TraceDetailView", () => {
  it("renders the waterfall, root cause and preselects the failing span", async () => {
    mockFetch({ "/traces/": () => jsonResponse(trace) });
    render(<TraceDetailView id={trace.trace_id} />);
    expect(await screen.findByTestId("waterfall")).toBeInTheDocument();
    expect(screen.getAllByTestId("waterfall-row")).toHaveLength(3);
    expect(screen.getByTestId("root-cause")).toHaveTextContent(/crm_lookup failed with TimeoutError/);
    expect(screen.getByTestId("root-cause")).toHaveTextContent(/responsible agent: qualifier/);
    expect(screen.getByTestId("span-details")).toHaveTextContent("TimeoutError");
    expect(screen.getByTestId("source-badge")).toHaveAttribute("data-source", "live");
  });

  it("switches to the tree view and selects spans", async () => {
    mockFetch({ "/traces/": () => jsonResponse(trace) });
    render(<TraceDetailView id={trace.trace_id} />);
    await screen.findByTestId("waterfall");
    fireEvent.click(screen.getByRole("tab", { name: "Tree" }));
    expect(screen.getByTestId("span-tree")).toBeInTheDocument();
    const nodes = screen.getAllByTestId("tree-node");
    expect(nodes).toHaveLength(3);
    fireEvent.click(nodes[1]!);
    expect(screen.getByTestId("span-details")).toHaveTextContent("openai / gpt-x");
  });

  it("omits root cause for healthy traces and shows linked evaluation", async () => {
    const healthy = { ...trace, status: "ok" as const, root_cause: null, evaluation: { experiment_id: "e".repeat(36), case_id: "t_001", passed: false, scores: { tool_selection: { metric_name: "tool_selection", score: 0, passed: false, reasoning: "", evidence: [], metadata: {} } } } };
    mockFetch({ "/traces/": () => jsonResponse(healthy) });
    render(<TraceDetailView id={trace.trace_id} />);
    await screen.findByTestId("waterfall");
    expect(screen.queryByTestId("root-cause")).not.toBeInTheDocument();
    expect(screen.getByTestId("trace-evaluation")).toHaveTextContent("tool_selection");
  });

  it("shows empty state for a trace without spans", async () => {
    mockFetch({ "/traces/": () => jsonResponse({ ...trace, spans: [], span_count: 0, root_cause: null }) });
    render(<TraceDetailView id={trace.trace_id} />);
    expect(await screen.findByText(/no spans/i)).toBeInTheDocument();
  });

  it("shows not-found as an error state", async () => {
    mockFetch({ "/traces/": () => errorResponse(404, "not_found", "trace not found") });
    render(<TraceDetailView id="nope" />);
    expect(await screen.findByRole("alert")).toHaveTextContent(/not found/i);
  });
});
