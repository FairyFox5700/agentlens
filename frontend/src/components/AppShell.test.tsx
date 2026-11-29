import { render, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { jsonResponse, mockFetch } from "@/test/fixtures";
import { AppShell, isActive } from "./AppShell";
import { describeStatus } from "./ConnectionBanner";

afterEach(() => vi.unstubAllGlobals());

describe("navigation", () => {
  it("lists every required page", () => {
    mockFetch({ "/api/status": () => jsonResponse({ apiUrl: "x", apiKeyConfigured: true, backend: "ok" }) });
    render(<AppShell><p>child</p></AppShell>);
    const nav = screen.getByRole("navigation", { name: "Primary" });
    for (const label of ["Dashboard", "Datasets", "Experiments", "Traces", "Regression center", "Alerts"]) {
      expect(nav).toHaveTextContent(label);
    }
  });
  it("matches active routes by prefix except the root", () => {
    expect(isActive("/", "/")).toBe(true);
    expect(isActive("/traces/abc", "/")).toBe(false);
    expect(isActive("/traces/abc", "/traces")).toBe(true);
    expect(isActive("/tracesx", "/traces")).toBe(false);
  });
});

describe("connection banner", () => {
  it("warns when the API key is not configured", async () => {
    mockFetch({ "/api/status": () => jsonResponse({ apiUrl: "http://x", apiKeyConfigured: false, backend: "ok" }) });
    render(<AppShell><p>child</p></AppShell>);
    await waitFor(() => expect(screen.getByRole("status")).toHaveTextContent(/AGENTLENS_API_KEY is not set/));
  });
  it("warns when the backend is unreachable and is silent when healthy", () => {
    expect(describeStatus({ apiUrl: "http://x", apiKeyConfigured: true, backend: "unreachable" })?.text).toMatch(/unreachable/);
    expect(describeStatus({ apiUrl: "http://x", apiKeyConfigured: true, backend: "error" })?.level).toBe("warn");
    expect(describeStatus({ apiUrl: "http://x", apiKeyConfigured: true, backend: "ok" })).toBeNull();
  });
});
