import { render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { MetricsTable, formatMetric } from "./MetricsTable";

describe("metrics table", () => {
  it("formats by metric family and keeps unconfigured cost as such", () => {
    expect(formatMetric({ name: "pass_rate", value: 0.5 })).toBe("50.0%");
    expect(formatMetric({ name: "token_f1", value: 0.5 })).toBe("0.500");
    expect(formatMetric({ name: "failure_rate", value: 0.075 })).toBe("7.5%");
    expect(formatMetric({ name: "p95_latency_ms", value: 1800 })).toBe("1,800 ms");
    expect(formatMetric({ name: "total_tokens", value: 12345 })).toBe("12,345");
    expect(formatMetric({ name: "estimated_cost_usd", value: null })).toBe("not configured");
    expect(formatMetric({ name: "pass_rate", value: null })).toBe("—");
    expect(formatMetric({ name: "pass_rate", value: 0 })).toBe("0.0%");
  });
  it("renders one row per metric", () => {
    render(<MetricsTable metrics={[{ name: "a", value: 1, n: 3, direction: "higher", kind: "deterministic" }, { name: "b", value: null, n: 0, direction: "lower", kind: "cost" }]} />);
    expect(screen.getAllByTestId("metric-row")).toHaveLength(2);
  });
});
