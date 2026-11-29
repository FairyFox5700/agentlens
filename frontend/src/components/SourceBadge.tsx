import { SOURCE_DESCRIPTION, SOURCE_LABEL } from "@/lib/source";
import type { DataSource, DataSourceSummary } from "@/lib/types";
import { Badge } from "./ui";

const TONE = { live: "green", seeded_demo: "violet", mixed: "amber", empty: "slate" } as const;

/** Always visible provenance marker: seeded demo data must never be mistaken for live data. */
export function SourceBadge({ source }: { source: DataSourceSummary | DataSource | null | undefined }) {
  const s: DataSourceSummary = source ?? "empty";
  return (
    <span data-testid="source-badge" data-source={s}>
      <Badge tone={TONE[s]} title={SOURCE_DESCRIPTION[s]}>
        {SOURCE_LABEL[s]}
      </Badge>
    </span>
  );
}

export function SourceBanner({ source }: { source: DataSourceSummary }) {
  if (source === "live") return null;
  const tone =
    source === "seeded_demo"
      ? "border-violet-200 bg-violet-50 text-violet-900"
      : source === "mixed"
        ? "border-amber-200 bg-amber-50 text-amber-900"
        : "border-slate-200 bg-slate-100 text-slate-700";
  return (
    <div role="note" data-testid="source-banner" className={`mb-4 rounded-md border px-3 py-2 text-sm ${tone}`}>
      <strong className="font-semibold">{SOURCE_LABEL[source]}:</strong> {SOURCE_DESCRIPTION[source]}
    </div>
  );
}
