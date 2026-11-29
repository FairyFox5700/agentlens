import { formatNumber, formatScore, DASH } from "@/lib/format";
import type { MetricValue } from "@/lib/types";
import { Table } from "./ui";

const MS_METRICS = /_ms$/;
const RATE_METRICS = /(_rate)$/;

export function formatMetric(m: Pick<MetricValue, "name" | "value">): string {
  if (m.value === null || m.value === undefined) return m.name === "estimated_cost_usd" || m.name === "cost_per_successful_task" ? "not configured" : DASH;
  if (MS_METRICS.test(m.name)) return `${formatNumber(m.value, 0)} ms`;
  if (RATE_METRICS.test(m.name)) return `${(m.value * 100).toFixed(1)}%`;
  if (m.name.includes("tokens") || m.name === "model_calls") return formatNumber(m.value, 0);
  if (m.name.includes("cost")) return `$${m.value.toFixed(4)}`;
  return formatScore(m.value);
}

export function MetricsTable({ metrics }: { metrics: MetricValue[] }) {
  return (
    <Table head={["Metric", "Value", "n", "Better when", "Kind"]} caption="Experiment metrics">
      {metrics.map((m) => (
        <tr key={m.name} data-testid="metric-row">
          <td className="td font-mono text-xs">{m.name}</td>
          <td className="td tabular-nums">{formatMetric(m)}</td>
          <td className="td tabular-nums text-slate-500">{m.n}</td>
          <td className="td text-slate-500">{m.direction === "lower" ? "lower" : "higher"}</td>
          <td className="td text-slate-500">{m.kind}</td>
        </tr>
      ))}
    </Table>
  );
}
