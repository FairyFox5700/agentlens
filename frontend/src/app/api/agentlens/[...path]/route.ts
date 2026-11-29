import { getServerConfig } from "@/lib/config";

export const dynamic = "force-dynamic";

const ALLOWED_METHODS = new Set(["GET", "POST"]);
const SAFE_SEGMENT = /^[A-Za-z0-9._~@%+=,:-]+$/;

function errorJson(status: number, code: string, message: string): Response {
  return Response.json({ error: { code, message, details: null } }, { status });
}

/**
 * Same-origin proxy to the AgentLens backend. The API key is attached here, server-side, from
 * AGENTLENS_API_KEY; the browser never sees it. Only /api/** on the configured backend is reachable.
 */
async function forward(req: Request, ctx: { params: Promise<{ path: string[] }> }): Promise<Response> {
  if (!ALLOWED_METHODS.has(req.method)) return errorJson(405, "method_not_allowed", `${req.method} is not allowed`);
  const { apiUrl, apiKey } = getServerConfig();
  if (!apiKey) {
    return errorJson(
      503,
      "api_key_not_configured",
      "AGENTLENS_API_KEY is not set on the frontend server. Set it (see frontend/.env.example) and restart.",
    );
  }
  const { path } = await ctx.params;
  if (!path.length || path.some((s) => s === "." || s === ".." || !SAFE_SEGMENT.test(s))) {
    return errorJson(400, "bad_path", "invalid proxy path");
  }
  const search = new URL(req.url).search;
  const target = `${apiUrl}/api/${path.map(encodeURIComponent).join("/")}${search}`;

  const headers: Record<string, string> = { "x-api-key": apiKey, accept: "application/json" };
  const init: RequestInit = { method: req.method, headers, cache: "no-store", signal: AbortSignal.timeout(30_000) };
  if (req.method === "POST") {
    headers["content-type"] = req.headers.get("content-type") ?? "application/json";
    init.body = await req.text();
  }
  let upstream: Response;
  try {
    upstream = await fetch(target, init);
  } catch {
    return errorJson(502, "backend_unreachable", `Cannot reach the AgentLens backend at ${apiUrl}.`);
  }
  const out = new Headers();
  const ct = upstream.headers.get("content-type");
  if (ct) out.set("content-type", ct);
  const cd = upstream.headers.get("content-disposition");
  if (cd) out.set("content-disposition", cd);
  out.set("cache-control", "no-store");
  return new Response(upstream.status === 204 ? null : await upstream.arrayBuffer(), { status: upstream.status, headers: out });
}

export const GET = forward;
export const POST = forward;
