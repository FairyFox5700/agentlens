import { describe, expect, it } from "vitest";
import { classifyCounts, classifySources } from "./source";

describe("source classification", () => {
  it("distinguishes live, seeded_demo, mixed and empty", () => {
    expect(classifySources([])).toBe("empty");
    expect(classifySources([{ source: "live" }, { source: "live" }])).toBe("live");
    expect(classifySources([{ source: "seeded_demo" }])).toBe("seeded_demo");
    expect(classifySources([{ source: "live" }, { source: "seeded_demo" }])).toBe("mixed");
    expect(classifySources([{}, { source: null }])).toBe("empty");
  });
  it("classifies counts", () => {
    expect(classifyCounts({ live: 0, seeded_demo: 0 })).toBe("empty");
    expect(classifyCounts({ live: 3, seeded_demo: 1 })).toBe("mixed");
  });
});
