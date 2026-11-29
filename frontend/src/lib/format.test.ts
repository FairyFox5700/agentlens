import { describe, expect, it } from "vitest";
import { DASH, formatDate, formatDelta, formatMs, formatNumber, formatPercent, formatScore, formatUsd, percentOf, shortId } from "./format";

describe("format", () => {
  it("renders missing values as a dash, never zero", () => {
    for (const f of [formatPercent, formatMs, formatScore, formatDelta, formatNumber]) {
      expect(f(null)).toBe(DASH);
      expect(f(undefined)).toBe(DASH);
      expect(f(Number.NaN)).toBe(DASH);
    }
    expect(formatDate(null)).toBe(DASH);
    expect(shortId(undefined)).toBe(DASH);
  });
  it("preserves real zeros", () => {
    expect(formatPercent(0)).toBe("0.0%");
    expect(formatMs(0)).toBe("0 ms");
    expect(formatNumber(0)).toBe("0");
  });
  it("formats values", () => {
    expect(formatPercent(0.1234)).toBe("12.3%");
    expect(formatMs(1500)).toBe("1.50 s");
    expect(formatMs(120.4)).toBe("120 ms");
    expect(formatScore(1)).toBe("1");
    expect(formatScore(0.66667)).toBe("0.667");
    expect(formatDelta(-0.5)).toBe("-0.500");
    expect(formatDelta(0.25)).toBe("+0.250");
    expect(formatDate("2025-10-09T08:00:00Z")).toBe("2025-10-09 08:00:00 UTC");
    expect(percentOf(1, 4)).toBe(25);
    expect(percentOf(1, 0)).toBe(0);
  });
  it("never invents a cost", () => {
    expect(formatUsd(null)).toBe("Not configured");
    expect(formatUsd(0.0025)).toBe("$0.0025");
    expect(formatUsd(12.5)).toBe("$12.50");
  });
});
