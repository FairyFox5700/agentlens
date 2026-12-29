import { render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { errorResponse, experiment, jsonResponse, mockFetch, report } from "@/test/fixtures";
import { ComparisonView } from "./ComparisonView";

afterEach(() => vi.unstubAllGlobals());
const id = "e1111111-0000-0000-0000-000000000000";

const base = (extra: Record<string, () => Response> = {}) => ({
  [`/experiments/${id}/comparison`]: () => jsonResponse(report),
  "/experiments?": () => jsonResponse({ items: [], total: 0, limit: 100, offset: 0 }),
  [`/experiments/${id}`]: () => jsonResponse(experiment({ id })),
  ...extra,
});

describe("ComparisonView", () => {
  it("renders verdict, metric statuses, significance and affected cases from the report", async () => {
    mockFetch(base());
    render(<ComparisonView id={id} />);
    expect(await screen.findByTestId("verdict")).toHaveTextContent(/regression/);
    const rows = screen.getAllByTestId("comparison-row");
    expect(rows).toHaveLength(2);
    expect(rows[0]).toHaveTextContent("exact_match");
    expect(rows[0]).toHaveTextContent("significant");
    expect(rows[1]).toHaveTextContent(/not tested/i);
    expect(screen.getByText("t_001")).toBeInTheDocument();
    expect(screen.getByText("params.accuracy")).toBeInTheDocument();
  });

  it("renders reports with null seed and eval_config fields", async () => {
    const nullableConfigReport = {
      ...report,
      config_diff: {
        app_config: { "params.accuracy": [1, 0.5] },
        eval_config: {},
        seed: null,
      },
    };
    mockFetch(base({ [`/experiments/${id}/comparison`]: () => jsonResponse(nullableConfigReport) }));
    render(<ComparisonView id={id} />);
    expect(await screen.findByTestId("verdict")).toHaveTextContent(/regression/);
    expect(screen.getByText("params.accuracy")).toBeInTheDocument();
  });

  it("explains a missing baseline rather than showing an error", async () => {
    mockFetch(base({ [`/experiments/${id}/comparison`]: () => errorResponse(400, "no_baseline", "no baseline") }));
    render(<ComparisonView id={id} />);
    expect(await screen.findByText(/no baseline selected/i)).toBeInTheDocument();
  });

  it("explains a dataset mismatch", async () => {
    mockFetch(base({ [`/experiments/${id}/comparison`]: () => errorResponse(409, "dataset_mismatch", "dataset versions differ") }));
    render(<ComparisonView id={id} />);
    expect(await screen.findByRole("alert")).toHaveTextContent(/cannot be compared/i);
  });
});
