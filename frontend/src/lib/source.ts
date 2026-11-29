import type { DataSource, DataSourceSummary } from "./types";

export interface SourceCounts {
  live: number;
  seeded_demo: number;
}

/** Classify a set of rows (or counts) as live, seeded_demo, mixed, or empty. */
export function classifySources(items: readonly { source?: DataSource | null }[]): DataSourceSummary {
  const counts: SourceCounts = { live: 0, seeded_demo: 0 };
  for (const it of items) {
    if (it.source === "live") counts.live += 1;
    else if (it.source === "seeded_demo") counts.seeded_demo += 1;
  }
  return classifyCounts(counts);
}

export function classifyCounts(c: SourceCounts): DataSourceSummary {
  if (c.live > 0 && c.seeded_demo > 0) return "mixed";
  if (c.live > 0) return "live";
  if (c.seeded_demo > 0) return "seeded_demo";
  return "empty";
}

export const SOURCE_LABEL: Record<DataSourceSummary, string> = {
  live: "Live",
  seeded_demo: "Seeded demo",
  mixed: "Mixed",
  empty: "No data",
};

export const SOURCE_DESCRIPTION: Record<DataSourceSummary, string> = {
  live: "All figures come from real runs and ingested production telemetry.",
  seeded_demo:
    "All figures come from the seeded demo corpus executed against deterministic mock applications. They are not production measurements.",
  mixed: "Figures combine live telemetry/runs and seeded demo runs. Filter by source before drawing conclusions.",
  empty: "Nothing has been recorded yet. Seed demo data or ingest traces to populate this view.",
};
