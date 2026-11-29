"use client";

import { useState } from "react";
import { EmptyState, ErrorState, PageHeader, Resource, StatusBadge, Table } from "@/components/ui";
import { ApiError, api, toApiError } from "@/lib/api";
import { formatNumber } from "@/lib/format";
import type { AlertEvaluation, AlertEvent, AlertOperator, AlertRule, AlertRuleInput, AlertSeverity, Page } from "@/lib/types";
import { useResource } from "@/lib/useResource";

export const ALERT_METRICS = ["trace_error_rate", "experiment_pass_rate", "experiment_hallucination_rate"] as const;

export function validateRule(f: { name: string; threshold: string; window_minutes: string; min_samples: string; cooldown_minutes: string }): string | null {
  if (!f.name.trim()) return "Name is required.";
  if (f.threshold.trim() === "" || Number.isNaN(Number(f.threshold))) return "Threshold must be a number.";
  if (!(Number(f.window_minutes) > 0)) return "Window must be a positive number of minutes.";
  if (!(Number.isInteger(Number(f.min_samples)) && Number(f.min_samples) >= 1)) return "Minimum samples must be an integer ≥ 1.";
  if (!(Number(f.cooldown_minutes) >= 0)) return "Cooldown must be ≥ 0.";
  return null;
}

export function AlertsView() {
  const [status, setStatus] = useState("active");
  const [evalResult, setEvalResult] = useState<AlertEvaluation | null>(null);
  const [actionError, setActionError] = useState<ApiError | null>(null);
  const rules = useResource<Page<AlertRule>>("alert-rules", (s) => api.get("/alerts/rules", undefined, s));
  const events = useResource<Page<AlertEvent>>(`alerts:${status}`, (s) => api.get("/alerts", { status, limit: 100 }, s));

  const run = async (fn: () => Promise<void>) => {
    setActionError(null);
    try {
      await fn();
    } catch (e) {
      setActionError(toApiError(e));
    }
  };
  const evaluate = () => run(async () => {
    setEvalResult(await api.post<AlertEvaluation>("/alerts/evaluate", {}));
    events.reload();
  });
  const resolve = (id: string) => run(async () => { await api.post(`/alerts/${id}/resolve`); events.reload(); });

  return (
    <>
      <PageHeader
        title="Alerts"
        subtitle="Rules are evaluated against persisted traces and experiments. Notifications are in-app unless a webhook is configured on the rule."
        actions={<button type="button" className="btn-primary" onClick={evaluate}>Evaluate rules now</button>}
      />
      {actionError ? <div className="mb-4"><ErrorState error={actionError} /></div> : null}
      {evalResult ? (
        <div role="status" data-testid="evaluation-result" className="card mb-4 p-3 text-sm">
          Evaluation fired <strong>{evalResult.fired}</strong> alert{evalResult.fired === 1 ? "" : "s"}.
          <ul className="mt-1 list-disc pl-5 text-xs text-slate-600">
            {evalResult.rules.map((r, i) => (
              <li key={r.rule_id ?? i}>{r.name ?? r.rule_id ?? "rule"}: {r.state} ({r.samples} samples{r.value === null ? "" : `, value ${formatNumber(r.value, 3)}`})</li>
            ))}
          </ul>
        </div>
      ) : null}

      <section className="mb-8">
        <div className="mb-2 flex items-center justify-between">
          <h2 className="text-sm font-semibold text-slate-700">Alert events</h2>
          <select aria-label="Filter alert events" className="input" value={status} onChange={(e) => setStatus(e.target.value)}>
            <option value="active">Active</option>
            <option value="resolved">Resolved</option>
            <option value="">All</option>
          </select>
        </div>
        <Resource state={events} isEmpty={(p) => p.total === 0} empty={<EmptyState title="No alerts" hint="Nothing has fired. Add a rule below and evaluate, or wait for the next evaluation." />}>
          {(p) => (
            <Table head={["Severity", "Metric", "Value", "Threshold", "Samples", "Status", "Notification", ""]} caption="Alert events">
              {p.items.map((a) => (
                <tr key={a.id} data-testid="alert-row">
                  <td className="td"><StatusBadge status={a.severity} /></td>
                  <td className="td font-mono text-xs">{a.metric}</td>
                  <td className="td tabular-nums">{formatNumber(a.value, 3)}</td>
                  <td className="td tabular-nums">{formatNumber(a.threshold, 3)}</td>
                  <td className="td tabular-nums">{a.samples}</td>
                  <td className="td"><StatusBadge status={a.status} /></td>
                  <td className="td text-xs">{a.notification_status.replaceAll("_", " ")}</td>
                  <td className="td">{a.status === "active" ? <button type="button" className="btn" onClick={() => resolve(a.id)}>Resolve</button> : null}</td>
                </tr>
              ))}
            </Table>
          )}
        </Resource>
      </section>

      <section>
        <h2 className="mb-2 text-sm font-semibold text-slate-700">Rules</h2>
        <Resource state={rules} isEmpty={(p) => p.total === 0} empty={<EmptyState title="No alert rules" hint="Create the first rule with the form below." />}>
          {(p) => (
            <Table head={["Name", "Condition", "Window", "Min samples", "Severity", "Cooldown", "Notification"]} caption="Alert rules">
              {p.items.map((r) => (
                <tr key={r.id}>
                  <td className="td">{r.name}</td>
                  <td className="td font-mono text-xs">{r.metric} {r.operator} {r.threshold}</td>
                  <td className="td tabular-nums">{r.window_minutes} min</td>
                  <td className="td tabular-nums">{r.min_samples}</td>
                  <td className="td"><StatusBadge status={r.severity} /></td>
                  <td className="td tabular-nums">{r.cooldown_minutes} min</td>
                  <td className="td text-xs">{r.notification_status.replaceAll("_", " ")}</td>
                </tr>
              ))}
            </Table>
          )}
        </Resource>
        <RuleForm onCreated={rules.reload} />
      </section>
    </>
  );
}

function RuleForm({ onCreated }: { onCreated: () => void }) {
  const [f, setF] = useState({ name: "", metric: "trace_error_rate", operator: ">" as AlertOperator, threshold: "0.1", window_minutes: "60", min_samples: "10", severity: "high" as AlertSeverity, cooldown_minutes: "30", webhook_url: "" });
  const [error, setError] = useState<string | null>(null);
  const [apiError, setApiError] = useState<ApiError | null>(null);
  const [busy, setBusy] = useState(false);
  const bind = (k: keyof typeof f) => (e: React.ChangeEvent<HTMLInputElement | HTMLSelectElement>) => setF({ ...f, [k]: e.target.value });

  const submit = async (e: React.FormEvent) => {
    e.preventDefault();
    setApiError(null);
    const v = validateRule(f);
    setError(v);
    if (v) return;
    const body: AlertRuleInput = {
      name: f.name.trim(), metric: f.metric, operator: f.operator, threshold: Number(f.threshold), window_minutes: Number(f.window_minutes),
      min_samples: Number(f.min_samples), severity: f.severity, cooldown_minutes: Number(f.cooldown_minutes),
      ...(f.webhook_url.trim() ? { webhook_url: f.webhook_url.trim() } : {}),
    };
    setBusy(true);
    try {
      await api.post("/alerts/rules", body);
      setF({ ...f, name: "" });
      onCreated();
    } catch (err) {
      setApiError(toApiError(err));
    } finally {
      setBusy(false);
    }
  };

  return (
    <form onSubmit={submit} className="card mt-4 grid grid-cols-2 gap-3 p-4 md:grid-cols-4" aria-label="Create alert rule">
      <label className="text-xs font-medium text-slate-600">Name<input className="input mt-1 w-full" value={f.name} onChange={bind("name")} /></label>
      <label className="text-xs font-medium text-slate-600">Metric
        <select className="input mt-1 w-full" value={f.metric} onChange={bind("metric")}>{ALERT_METRICS.map((m) => <option key={m}>{m}</option>)}</select>
      </label>
      <label className="text-xs font-medium text-slate-600">Operator
        <select className="input mt-1 w-full" value={f.operator} onChange={bind("operator")}>{[">", ">=", "<", "<="].map((m) => <option key={m}>{m}</option>)}</select>
      </label>
      <label className="text-xs font-medium text-slate-600">Threshold<input className="input mt-1 w-full" inputMode="decimal" value={f.threshold} onChange={bind("threshold")} /></label>
      <label className="text-xs font-medium text-slate-600">Window (min)<input className="input mt-1 w-full" inputMode="numeric" value={f.window_minutes} onChange={bind("window_minutes")} /></label>
      <label className="text-xs font-medium text-slate-600">Min samples<input className="input mt-1 w-full" inputMode="numeric" value={f.min_samples} onChange={bind("min_samples")} /></label>
      <label className="text-xs font-medium text-slate-600">Severity
        <select className="input mt-1 w-full" value={f.severity} onChange={bind("severity")}>{["low", "medium", "high", "critical"].map((m) => <option key={m}>{m}</option>)}</select>
      </label>
      <label className="text-xs font-medium text-slate-600">Cooldown (min)<input className="input mt-1 w-full" inputMode="numeric" value={f.cooldown_minutes} onChange={bind("cooldown_minutes")} /></label>
      <label className="col-span-2 text-xs font-medium text-slate-600 md:col-span-3">Webhook URL (optional)<input className="input mt-1 w-full" type="url" placeholder="https://hooks.example.com/agentlens" value={f.webhook_url} onChange={bind("webhook_url")} /></label>
      <div className="flex items-end"><button type="submit" className="btn-primary w-full" disabled={busy}>{busy ? "Creating…" : "Create rule"}</button></div>
      {error ? <p role="alert" className="col-span-full text-sm text-red-700">{error}</p> : null}
      {apiError ? <div className="col-span-full"><ErrorState error={apiError} /></div> : null}
    </form>
  );
}
