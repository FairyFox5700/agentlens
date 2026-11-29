import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { GET, POST } from "./api/agentlens/[...path]/route";

const ctx = (path: string[]) => ({ params: Promise.resolve({ path }) });
const env = { ...process.env };

beforeEach(() => {
  process.env.AGENTLENS_API_URL = "http://backend:8000";
  process.env.AGENTLENS_API_KEY = "al_test_key";
});
afterEach(() => {
  process.env = { ...env };
  vi.unstubAllGlobals();
});

describe("API proxy", () => {
  it("attaches the key server-side and forwards path and query to /api/**", async () => {
    const fetchMock = vi.fn<typeof fetch>(async () => new Response(JSON.stringify({ ok: 1 }), { status: 200, headers: { "content-type": "application/json" } }));
    vi.stubGlobal("fetch", fetchMock);
    const res = await GET(new Request("http://localhost:3000/api/agentlens/datasets?limit=5"), ctx(["datasets"]));
    expect(res.status).toBe(200);
    const [url, init] = fetchMock.mock.calls[0]! as [string, RequestInit];
    expect(url).toBe("http://backend:8000/api/datasets?limit=5");
    expect((init.headers as Record<string, string>)["x-api-key"]).toBe("al_test_key");
    expect(JSON.stringify(await res.json())).not.toContain("al_test_key");
  });

  it("fails with an actionable 503 when the key is not configured (no hardcoded fallback)", async () => {
    delete process.env.AGENTLENS_API_KEY;
    const fetchMock = vi.fn();
    vi.stubGlobal("fetch", fetchMock);
    const res = await GET(new Request("http://localhost:3000/api/agentlens/datasets"), ctx(["datasets"]));
    expect(res.status).toBe(503);
    expect((await res.json()).error.code).toBe("api_key_not_configured");
    expect(fetchMock).not.toHaveBeenCalled();
  });

  it("rejects path traversal", async () => {
    vi.stubGlobal("fetch", vi.fn());
    const res = await GET(new Request("http://localhost:3000/x"), ctx(["..", "etc"]));
    expect(res.status).toBe(400);
  });

  it("passes upstream error envelopes and statuses through", async () => {
    vi.stubGlobal("fetch", vi.fn(async () => new Response(JSON.stringify({ error: { code: "unauthorized", message: "bad key" } }), { status: 401, headers: { "content-type": "application/json" } })));
    const res = await GET(new Request("http://localhost:3000/x"), ctx(["datasets"]));
    expect(res.status).toBe(401);
    expect((await res.json()).error.code).toBe("unauthorized");
  });

  it("returns 502 when the backend is down", async () => {
    vi.stubGlobal("fetch", vi.fn(async () => { throw new TypeError("ECONNREFUSED"); }));
    const res = await GET(new Request("http://localhost:3000/x"), ctx(["datasets"]));
    expect(res.status).toBe(502);
    expect((await res.json()).error.code).toBe("backend_unreachable");
  });

  it("forwards POST bodies", async () => {
    const fetchMock = vi.fn<typeof fetch>(async () => new Response("{}", { status: 202, headers: { "content-type": "application/json" } }));
    vi.stubGlobal("fetch", fetchMock);
    const res = await POST(new Request("http://localhost:3000/x", { method: "POST", body: JSON.stringify({ a: 1 }), headers: { "content-type": "application/json" } }), ctx(["experiments", "abc", "run"]));
    expect(res.status).toBe(202);
    const [url, init] = fetchMock.mock.calls[0]! as [string, RequestInit];
    expect(url).toBe("http://backend:8000/api/experiments/abc/run");
    expect(init.body).toBe('{"a":1}');
  });
});
