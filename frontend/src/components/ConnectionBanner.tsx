"use client";

import { useEffect, useState } from "react";
import type { ConnectionStatus } from "@/app/api/status/route";

export function describeStatus(s: ConnectionStatus): { level: "ok" | "warn" | "error"; text: string } | null {
  if (!s.apiKeyConfigured) {
    return {
      level: "error",
      text: "AGENTLENS_API_KEY is not set on the frontend server, so no data can be loaded. Copy frontend/.env.example to frontend/.env.local and set it.",
    };
  }
  if (s.backend === "unreachable") {
    return { level: "error", text: `The AgentLens backend is unreachable at ${s.apiUrl}. Data below may be missing or stale.` };
  }
  if (s.backend === "error") {
    return { level: "warn", text: `The backend at ${s.apiUrl} responded but is not ready (database check failed).` };
  }
  return null;
}

export function ConnectionBanner() {
  const [status, setStatus] = useState<ConnectionStatus | null>(null);
  useEffect(() => {
    const ctrl = new AbortController();
    fetch("/api/status", { cache: "no-store", signal: ctrl.signal })
      .then((r) => r.json() as Promise<ConnectionStatus>)
      .then(setStatus)
      .catch(() => undefined);
    return () => ctrl.abort();
  }, []);
  const d = status ? describeStatus(status) : null;
  if (!d) return null;
  const color = d.level === "error" ? "bg-red-50 text-red-800 border-red-200" : "bg-amber-50 text-amber-800 border-amber-200";
  return (
    <div role="status" className={`border-b px-4 py-2 text-sm ${color}`}>
      <div className="mx-auto max-w-7xl">{d.text}</div>
    </div>
  );
}
