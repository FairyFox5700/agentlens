import { fireEvent, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { errorResponse, experiment, jsonResponse, mockFetch } from "@/test/fixtures";
import { ExperimentDetailView, isActiveStatus } from "./ExperimentDetailView";

afterEach(() => vi.unstubAllGlobals());
const id = "e1111111-0000-0000-0000-000000000000";
const result = (case_id: string, passed: boolean) => ({
  case_id, status: "ok", error: null, output: { answer: "x" }, retrieved: [], tool_calls: [],
  scores: { exact_match: { metric_name: "exact_match", score: passed ? 1 : 0, passed, reasoning: "because", evidence: [], metadata: {} } },
  passed, latency_ms: 120, input_tokens: 10, output_tokens: 5, model_calls: 1, retries: 0, trace_id: "f".repeat(32),
});

describe("ExperimentDetailView", () => {
  it("renders metrics with seeded label and per-case results with reasoning on expand", async () => {
    mockFetch({
      [`/experiments/${id}/results`]: () => jsonResponse({ items: [result("t_001", true), result("t_002", false)], total: 2, limit: 25, offset: 0 }),
      [`/experiments/${id}`]: () => jsonResponse(experiment({ id })),
    });
    render(<ExperimentDetailView id={id} />);
    expect(await screen.findAllByTestId("metric-row")).toHaveLength(3);
    expect(screen.getByTestId("source-banner")).toHaveTextContent(/seeded demo/i);
    expect(screen.getByText("not configured")).toBeInTheDocument();
    expect(await screen.findAllByTestId("result-row")).toHaveLength(2);
    fireEvent.click(screen.getByRole("button", { name: "t_002" }));
    expect(screen.getByLabelText("scores with reasoning and evidence")).toHaveTextContent("because");
  });

  it("flags partial runs", async () => {
    mockFetch({
      [`/experiments/${id}/results`]: () => jsonResponse({ items: [], total: 0, limit: 25, offset: 0 }),
      [`/experiments/${id}`]: () => jsonResponse(experiment({ id, status: "cancelled", partial: true, completed_cases: 10 })),
    });
    render(<ExperimentDetailView id={id} />);
    expect(await screen.findByText(/partial run/i)).toHaveTextContent("10");
  });

  it("shows failure details and error state for unknown experiments", async () => {
    mockFetch({ "/experiments/": () => errorResponse(404, "not_found", "experiment not found") });
    render(<ExperimentDetailView id="nope" />);
    expect(await screen.findByRole("alert")).toHaveTextContent(/not found/i);
  });

  it("knows which statuses are polled", () => {
    expect(isActiveStatus("running")).toBe(true);
    expect(isActiveStatus("queued")).toBe(true);
    expect(isActiveStatus("completed")).toBe(false);
  });
});
