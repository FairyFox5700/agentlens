import { afterEach, describe, expect, it, vi } from "vitest";
import { errorResponse, jsonResponse, mockFetch } from "@/test/fixtures";
import { ApiError, api, buildQuery, toApiError } from "./api";

afterEach(() => vi.unstubAllGlobals());

describe("api client", () => {
  it("builds queries, skipping empty values", () => {
    expect(buildQuery({ a: 1, b: "", c: undefined, d: null, e: false, f: "x y" })).toBe("?a=1&e=false&f=x+y");
    expect(buildQuery()).toBe("");
  });

  it("calls the same-origin proxy and never sends credentials from the browser", async () => {
    const { calls } = mockFetch({ "/api/agentlens/datasets": () => jsonResponse({ items: [], total: 0, limit: 10, offset: 0 }) });
    await api.get("/datasets", { limit: 10 });
    expect(calls[0]!.url).toBe("/api/agentlens/datasets?limit=10");
    expect(JSON.stringify(calls[0]!.init)).not.toMatch(/x-api-key|authorization/i);
  });

  it("maps the backend error envelope to ApiError", async () => {
    mockFetch({ "/x": () => errorResponse(409, "dataset_mismatch", "different versions") });
    await expect(api.get("/x")).rejects.toMatchObject({ status: 409, code: "dataset_mismatch", message: "different versions" });
  });

  it("handles non-JSON error bodies and network failures", async () => {
    mockFetch({ "/html": () => new Response("<html>bad gateway</html>", { status: 502 }) });
    await expect(api.get("/html")).rejects.toMatchObject({ status: 502, code: "http_error" });
    vi.stubGlobal("fetch", vi.fn(async () => { throw new TypeError("fetch failed"); }));
    await expect(api.get("/y")).rejects.toMatchObject({ status: 0, code: "network_error" });
  });

  it("posts JSON bodies", async () => {
    const { calls } = mockFetch({ "/run": () => jsonResponse({ status: "queued" }, 202) });
    await expect(api.post("/experiments/1/run")).resolves.toEqual({ status: "queued" });
    expect(calls[0]!.init?.method).toBe("POST");
  });

  it("wraps unknown errors", () => {
    expect(toApiError(new Error("boom"))).toBeInstanceOf(ApiError);
    expect(toApiError("str").code).toBe("network_error");
  });
});
