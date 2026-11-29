import { render, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { emptySummary, errorResponse, experiment, jsonResponse, mockFetch } from "@/test/fixtures";
import { DashboardView } from "./DashboardView";

afterEach(() => vi.unstubAllGlobals());

describe("DashboardView", () => {
  it("shows a loading state first", () => {
    mockFetch({ "/dashboard/summary": () => new Promise<Response>(() => undefined) });
    render(<DashboardView />);
    expect(screen.getByRole("status")).toHaveTextContent(/loading dashboard/i);
  });

  it("shows an empty state, no stat cards and no invented numbers when the backend has no data", async () => {
    mockFetch({ "/dashboard/summary": () => jsonResponse(emptySummary) });
    render(<DashboardView />);
    expect(await screen.findByTestId("empty-state")).toHaveTextContent(/no evaluation data yet/i);
    expect(screen.queryAllByTestId("stat-card")).toHaveLength(0);
    expect(screen.getByTestId("source-badge")).toHaveAttribute("data-source", "empty");
  });

  it("renders backend numbers verbatim and labels seeded demo data", async () => {
    mockFetch({
      "/dashboard/summary": () =>
        jsonResponse({
          ...emptySummary,
          data_source: "seeded_demo",
          experiments: { total: 3, by_status: { completed: 3 } },
          datasets: 2,
          applications: 1,
          avg_quality_score: 0.8125,
          hallucination_rate: 0.1,
          traces: { total: 121, p95_ms: 1800, error_rate: 0.25, source_breakdown: { live: 0, seeded_demo: 121 } },
          llm_requests: 777,
          regression_count: 1,
          active_alerts: 2,
          source_breakdown: { live: 0, seeded_demo: 124 },
          recent_experiments: [experiment({ name: "my-seeded-run" })],
        }),
    });
    render(<DashboardView />);
    expect(await screen.findByText("81.3%")).toBeInTheDocument();
    expect(screen.getByText("777")).toBeInTheDocument();
    expect(screen.getByText("1.80 s")).toBeInTheDocument();
    expect(screen.getByText("25.0%")).toBeInTheDocument();
    expect(screen.getByText("0 live · 121 seeded")).toBeInTheDocument();
    expect(screen.queryByText("0 live · 124 seeded")).not.toBeInTheDocument();
    expect(screen.getByTestId("source-banner")).toHaveTextContent(/seeded demo/i);
    expect(screen.getByText("my-seeded-run")).toBeInTheDocument();
    // cost is null in the payload -> never rendered as $0
    expect(screen.getByText("Not configured")).toBeInTheDocument();
    expect(screen.queryByText("$0.0000")).not.toBeInTheDocument();
  });

  it("flags mixed data", async () => {
    mockFetch({ "/dashboard/summary": () => jsonResponse({ ...emptySummary, data_source: "mixed", datasets: 1, source_breakdown: { live: 1, seeded_demo: 3 } }) });
    render(<DashboardView />);
    await waitFor(() => expect(screen.getByTestId("source-banner")).toHaveTextContent(/mixed/i));
    expect(screen.getAllByTestId("source-badge")[0]).toHaveAttribute("data-source", "mixed");
  });

  it("shows live data without a warning banner", async () => {
    mockFetch({ "/dashboard/summary": () => jsonResponse({ ...emptySummary, data_source: "live", datasets: 1, source_breakdown: { live: 5, seeded_demo: 0 } }) });
    render(<DashboardView />);
    await waitFor(() => expect(screen.getAllByTestId("stat-card").length).toBeGreaterThan(0));
    expect(screen.queryByTestId("source-banner")).not.toBeInTheDocument();
    expect(screen.getByTestId("source-badge")).toHaveAttribute("data-source", "live");
  });

  it("shows an actionable error when the API key is missing and allows retry", async () => {
    mockFetch({ "/dashboard/summary": () => errorResponse(503, "api_key_not_configured", "AGENTLENS_API_KEY is not set") });
    render(<DashboardView />);
    const alert = await screen.findByRole("alert");
    expect(alert).toHaveTextContent(/api key not configured/i);
    expect(alert).toHaveTextContent(/AGENTLENS_API_KEY/);
    expect(screen.getByRole("button", { name: /retry/i })).toBeInTheDocument();
  });

  it("shows a backend-unreachable error", async () => {
    mockFetch({ "/dashboard/summary": () => errorResponse(502, "backend_unreachable", "Cannot reach") });
    render(<DashboardView />);
    expect(await screen.findByRole("alert")).toHaveTextContent(/backend unreachable/i);
  });
});
