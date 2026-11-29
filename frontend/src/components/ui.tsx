"use client";

import Link from "next/link";
import type { ReactNode } from "react";
import { ApiError } from "@/lib/api";
import { DASH } from "@/lib/format";
import type { ResourceState } from "@/lib/useResource";

export function PageHeader({ title, subtitle, actions }: { title: string; subtitle?: ReactNode; actions?: ReactNode }) {
  return (
    <div className="mb-5 flex flex-wrap items-start justify-between gap-3">
      <div>
        <h1 className="text-xl font-semibold text-slate-900">{title}</h1>
        {subtitle ? <p className="mt-1 text-sm text-slate-600">{subtitle}</p> : null}
      </div>
      {actions ? <div className="flex items-center gap-2">{actions}</div> : null}
    </div>
  );
}

export function Loading({ label = "Loading…" }: { label?: string }) {
  return (
    <div role="status" aria-live="polite" className="card flex items-center gap-3 p-6 text-sm text-slate-600">
      <span className="h-4 w-4 animate-spin rounded-full border-2 border-slate-300 border-t-indigo-600" aria-hidden />
      {label}
    </div>
  );
}

export function EmptyState({ title, hint, action }: { title: string; hint?: ReactNode; action?: ReactNode }) {
  return (
    <div className="card p-8 text-center" data-testid="empty-state">
      <p className="text-sm font-semibold text-slate-800">{title}</p>
      {hint ? <p className="mx-auto mt-1 max-w-xl text-sm text-slate-600">{hint}</p> : null}
      {action ? <div className="mt-4">{action}</div> : null}
    </div>
  );
}

export function explainError(err: ApiError): { title: string; hint: string } {
  switch (err.code) {
    case "api_key_not_configured":
      return { title: "API key not configured", hint: "Set AGENTLENS_API_KEY for the frontend server (see frontend/.env.example), then reload." };
    case "backend_unreachable":
    case "network_error":
      return { title: "Backend unreachable", hint: "Check that the AgentLens API is running and AGENTLENS_API_URL points to it." };
    case "unauthorized":
      return { title: "Authentication failed", hint: "The configured AGENTLENS_API_KEY was rejected by the backend. It may be wrong or revoked." };
    case "not_found":
      return { title: "Not found", hint: "This resource does not exist or belongs to another organization." };
    default:
      if (err.status === 404) return { title: "Not found", hint: "The backend does not expose this resource (yet)." };
      return { title: "Request failed", hint: "The backend returned an error." };
  }
}

export function ErrorState({ error, onRetry }: { error: ApiError; onRetry?: () => void }) {
  const { title, hint } = explainError(error);
  return (
    <div role="alert" className="card border-red-200 bg-red-50 p-6">
      <p className="text-sm font-semibold text-red-800">{title}</p>
      <p className="mt-1 text-sm text-red-700">{hint}</p>
      <p className="mt-2 font-mono text-xs text-red-700">
        {error.status ? `HTTP ${error.status} · ` : ""}
        {error.code}: {error.message}
      </p>
      {onRetry ? (
        <button type="button" className="btn mt-3" onClick={onRetry}>
          Retry
        </button>
      ) : null}
    </div>
  );
}

/** Renders loading / error / data. `isEmpty` decides when the empty state replaces the children. */
export function Resource<T>({
  state,
  children,
  isEmpty,
  empty,
  loadingLabel,
}: {
  state: ResourceState<T>;
  children: (data: T) => ReactNode;
  isEmpty?: (data: T) => boolean;
  empty?: ReactNode;
  loadingLabel?: string;
}) {
  if (state.error) return <ErrorState error={state.error} onRetry={state.reload} />;
  if (state.loading || state.data === undefined) return <Loading label={loadingLabel} />;
  if (isEmpty?.(state.data)) return <>{empty ?? <EmptyState title="Nothing here yet" />}</>;
  return <>{children(state.data)}</>;
}

export function StatCard({
  label,
  value,
  hint,
  tone = "default",
}: {
  label: string;
  value: ReactNode;
  hint?: ReactNode;
  tone?: "default" | "bad" | "good";
}) {
  const color = tone === "bad" ? "text-red-700" : tone === "good" ? "text-emerald-700" : "text-slate-900";
  return (
    <div className="card p-4" data-testid="stat-card">
      <div className="text-xs font-medium uppercase tracking-wide text-slate-500">{label}</div>
      <div className={`mt-1 text-2xl font-semibold ${color}`}>{value}</div>
      {hint ? <div className="mt-1 text-xs text-slate-500">{hint}</div> : null}
    </div>
  );
}

const TONES: Record<string, string> = {
  green: "bg-emerald-50 text-emerald-700 ring-emerald-600/20",
  red: "bg-red-50 text-red-700 ring-red-600/20",
  amber: "bg-amber-50 text-amber-800 ring-amber-600/20",
  blue: "bg-sky-50 text-sky-700 ring-sky-600/20",
  slate: "bg-slate-100 text-slate-700 ring-slate-500/20",
  violet: "bg-violet-50 text-violet-700 ring-violet-600/20",
};

export function Badge({ tone = "slate", children, title }: { tone?: keyof typeof TONES; children: ReactNode; title?: string }) {
  return (
    <span title={title} className={`inline-flex items-center rounded-full px-2 py-0.5 text-xs font-medium ring-1 ring-inset ${TONES[tone]}`}>
      {children}
    </span>
  );
}

const STATUS_TONE: Record<string, keyof typeof TONES> = {
  completed: "green", ok: "green", resolved: "green", improvement: "green", improved: "green", firing: "red",
  failed: "red", error: "red", regression: "red", regressed: "red", timeout: "red", active: "red",
  running: "blue", queued: "blue", created: "slate", cancelled: "slate", no_change: "slate", unchanged: "slate",
  inconclusive: "amber", insufficient_data: "amber", insufficient_samples: "amber", cooldown: "amber",
  critical: "red", high: "red", major: "red", medium: "amber", minor: "amber", low: "slate",
};

export function StatusBadge({ status }: { status: string }) {
  return <Badge tone={STATUS_TONE[status] ?? "slate"}>{status.replaceAll("_", " ")}</Badge>;
}

export function Table({ head, children, caption }: { head: ReactNode[]; children: ReactNode; caption?: string }) {
  return (
    <div className="card overflow-x-auto">
      <table className="min-w-full divide-y divide-slate-200">
        {caption ? <caption className="sr-only">{caption}</caption> : null}
        <thead className="bg-slate-50">
          <tr>
            {head.map((h, i) => (
              <th key={i} scope="col" className="th">
                {h}
              </th>
            ))}
          </tr>
        </thead>
        <tbody className="divide-y divide-slate-100">{children}</tbody>
      </table>
    </div>
  );
}

export function Pagination({
  total,
  limit,
  offset,
  onChange,
}: {
  total: number;
  limit: number;
  offset: number;
  onChange: (offset: number) => void;
}) {
  if (total <= limit) return <div className="mt-2 text-xs text-slate-500">{total} item{total === 1 ? "" : "s"}</div>;
  const from = total === 0 ? 0 : offset + 1;
  const to = Math.min(total, offset + limit);
  return (
    <div className="mt-3 flex items-center justify-between text-sm text-slate-600">
      <span>
        {from}–{to} of {total}
      </span>
      <div className="flex gap-2">
        <button type="button" className="btn" disabled={offset <= 0} onClick={() => onChange(Math.max(0, offset - limit))}>
          Previous
        </button>
        <button type="button" className="btn" disabled={offset + limit >= total} onClick={() => onChange(offset + limit)}>
          Next
        </button>
      </div>
    </div>
  );
}

export function IdLink({ href, id, n = 8 }: { href: string; id: string | null | undefined; n?: number }) {
  if (!id) return <span className="text-slate-400">{DASH}</span>;
  return (
    <Link href={href} className="font-mono text-xs text-indigo-700 hover:underline" title={id}>
      {id.length > n ? id.slice(0, n) : id}
    </Link>
  );
}

export function JsonBlock({ value, label }: { value: unknown; label?: string }) {
  return (
    <pre aria-label={label} className="max-h-72 overflow-auto rounded-md bg-slate-900 p-3 text-xs text-slate-100">
      {JSON.stringify(value, null, 2)}
    </pre>
  );
}

export function Field({ label, children }: { label: string; children: ReactNode }) {
  return (
    <div>
      <dt className="text-xs font-medium uppercase tracking-wide text-slate-500">{label}</dt>
      <dd className="mt-0.5 text-sm text-slate-900">{children}</dd>
    </div>
  );
}
