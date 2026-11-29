import { getServerConfig } from "@/lib/config";

export const dynamic = "force-dynamic";

export interface ConnectionStatus {
  apiUrl: string;
  apiKeyConfigured: boolean;
  backend: "ok" | "unreachable" | "error";
  database?: string;
  executionMode?: string;
}

/** Reports connectivity only; never returns the key. */
export async function GET(): Promise<Response> {
  const { apiUrl, apiKey } = getServerConfig();
  const status: ConnectionStatus = { apiUrl, apiKeyConfigured: !!apiKey, backend: "unreachable" };
  try {
    const res = await fetch(`${apiUrl}/readyz`, { cache: "no-store", signal: AbortSignal.timeout(3000) });
    if (res.ok) {
      const body = (await res.json()) as { database?: string; execution_mode?: string };
      status.backend = "ok";
      status.database = body.database;
      status.executionMode = body.execution_mode;
    } else {
      status.backend = "error";
    }
  } catch {
    status.backend = "unreachable";
  }
  return Response.json(status, { headers: { "cache-control": "no-store" } });
}
