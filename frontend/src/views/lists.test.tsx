import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { experiment, jsonResponse, mockFetch } from "@/test/fixtures";
import { DatasetsView } from "./DatasetsView";
import { ExperimentsView } from "./ExperimentsView";
import { RegressionCenterView } from "./RegressionCenterView";
import { TracesView } from "./TracesView";

afterEach(() => vi.unstubAllGlobals());
const empty = () => jsonResponse({ items: [], total: 0, limit: 25, offset: 0 });

describe("empty states", () => {
  it.each([
    ["datasets", "/datasets", DatasetsView],
    ["experiments", "/experiments", ExperimentsView],
    ["regressions", "/regressions", RegressionCenterView],
    ["traces", "/traces", TracesView],
  ] as const)("%s shows an empty state when the backend returns nothing", async (_n, path, View) => {
    mockFetch({ [path]: empty });
    render(<View />);
    expect(await screen.findByTestId("empty-state")).toBeInTheDocument();
  });
});

describe("DatasetsView", () => {
  it("lists datasets with source badges and version info", async () => {
    mockFetch({ "/datasets": () => jsonResponse({ items: [
      { id: "d1", name: "seed-llm", description: "", application_type: "llm", source: "seeded_demo", latest_version: 2, case_count: 40, created_at: "2025-10-09T08:00:00Z" },
      { id: "d2", name: "prod-qa", description: "", application_type: "rag", source: "live", latest_version: 1, case_count: 12, created_at: "2025-10-09T08:00:00Z" },
    ], total: 2, limit: 25, offset: 0 }) });
    render(<DatasetsView />);
    expect(await screen.findByText("seed-llm")).toBeInTheDocument();
    const badges = screen.getAllByTestId("source-badge");
    expect(badges.map((b) => b.getAttribute("data-source"))).toEqual(["seeded_demo", "live"]);
    expect(screen.getByText("v2")).toBeInTheDocument();
  });

  it("passes the type filter to the backend", async () => {
    const { calls } = mockFetch({ "/datasets": empty });
    render(<DatasetsView />);
    await screen.findByTestId("empty-state");
    fireEvent.change(screen.getByLabelText("Filter by application type"), { target: { value: "rag" } });
    await waitFor(() => expect(calls.some((c) => c.url.includes("application_type=rag"))).toBe(true));
  });
});

describe("ExperimentsView", () => {
  it("shows progress and compare link only when a baseline exists", async () => {
    mockFetch({ "/experiments": () => jsonResponse({ items: [experiment({ name: "cand", baseline_experiment_id: "b1", failed_cases: 2 }), experiment({ id: "e2", name: "solo" })], total: 2, limit: 25, offset: 0 }) });
    render(<ExperimentsView />);
    expect(await screen.findByText("cand")).toBeInTheDocument();
    expect(screen.getAllByRole("link", { name: "compare" })).toHaveLength(1);
    expect(screen.getByText(/2 failed/)).toBeInTheDocument();
  });

  it("paginates using backend totals", async () => {
    const { calls } = mockFetch({ "/experiments": () => jsonResponse({ items: [experiment()], total: 60, limit: 25, offset: 0 }) });
    render(<ExperimentsView />);
    await screen.findByText("1–25 of 60");
    fireEvent.click(screen.getByRole("button", { name: "Next" }));
    await waitFor(() => expect(calls.some((c) => c.url.includes("offset=25"))).toBe(true));
  });
});

describe("TracesView", () => {
  const t = { trace_id: "a".repeat(32), name: "run", status: "error", application_id: "app", workflow_id: null, experiment_id: null, case_id: null, duration_ms: 1200, span_count: 4, error_count: 1, input_tokens: 5, output_tokens: 6, origin: "ingest", source: "live" };
  it("lists traces and applies filters via query params", async () => {
    const { calls } = mockFetch({ "/traces": () => jsonResponse({ items: [t], total: 1, limit: 25, offset: 0 }) });
    render(<TracesView />);
    expect(await screen.findByTestId("trace-row")).toHaveTextContent("1.20 s");
    fireEvent.change(screen.getByLabelText("Status"), { target: { value: "error" } });
    fireEvent.change(screen.getByLabelText("Agent"), { target: { value: "router" } });
    fireEvent.click(screen.getByRole("button", { name: "Apply" }));
    await waitFor(() => expect(calls.some((c) => c.url.includes("status=error") && c.url.includes("agent=router"))).toBe(true));
  });

  it("explains filtered-empty differently from truly empty", async () => {
    mockFetch({ "/traces": empty });
    render(<TracesView />);
    await screen.findByText("No traces yet");
    fireEvent.change(screen.getByLabelText("Status"), { target: { value: "error" } });
    fireEvent.click(screen.getByRole("button", { name: "Apply" }));
    expect(await screen.findByText("No traces match these filters")).toBeInTheDocument();
  });
});

describe("RegressionCenterView", () => {
  it("lists reports with verdict and severity", async () => {
    mockFetch({ "/regressions": () => jsonResponse({ items: [{ id: "r".repeat(36), candidate_experiment_id: "c".repeat(36), baseline_experiment_id: "b".repeat(36), verdict: "regression", severity: "critical", source: "seeded_demo", created_at: "2025-10-09T08:00:00Z" }], total: 1, limit: 25, offset: 0 }) });
    render(<RegressionCenterView />);
    expect(await screen.findByText("regression")).toBeInTheDocument();
    expect(screen.getByText("critical")).toBeInTheDocument();
    expect(screen.getByTestId("source-badge")).toHaveAttribute("data-source", "seeded_demo");
  });
});
