import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";
import { errorResponse, jsonResponse, mockFetch } from "@/test/fixtures";
import { AlertsView, validateRule } from "./AlertsView";

afterEach(() => vi.unstubAllGlobals());

const page = (items: unknown[]) => jsonResponse({ items, total: items.length, limit: 100, offset: 0 });
const event = { id: "a1", rule_id: "r1", metric: "trace_error_rate", severity: "high", value: 0.6, threshold: 0.3, samples: 10, status: "active", notification_status: "in_app_only" };

describe("validateRule", () => {
  const ok = { name: "n", threshold: "0.3", window_minutes: "60", min_samples: "5", cooldown_minutes: "30" };
  it("accepts a valid rule", () => expect(validateRule(ok)).toBeNull());
  it("rejects bad input", () => {
    expect(validateRule({ ...ok, name: " " })).toMatch(/name/i);
    expect(validateRule({ ...ok, threshold: "abc" })).toMatch(/threshold/i);
    expect(validateRule({ ...ok, threshold: "" })).toMatch(/threshold/i);
    expect(validateRule({ ...ok, window_minutes: "0" })).toMatch(/window/i);
    expect(validateRule({ ...ok, min_samples: "0" })).toMatch(/samples/i);
    expect(validateRule({ ...ok, min_samples: "1.5" })).toMatch(/samples/i);
    expect(validateRule({ ...ok, cooldown_minutes: "-1" })).toMatch(/cooldown/i);
  });
});

describe("AlertsView", () => {
  it("shows empty states for no alerts and no rules", async () => {
    mockFetch({ "/alerts/rules": () => page([]), "/alerts?": () => page([]) });
    render(<AlertsView />);
    await waitFor(() => expect(screen.getAllByTestId("empty-state")).toHaveLength(2));
  });

  it("lists active alerts and resolves one", async () => {
    let resolved = false;
    const { calls } = mockFetch({
      "/alerts/rules": () => page([]),
      "/alerts/a1/resolve": () => { resolved = true; return jsonResponse({ ...event, status: "resolved" }); },
      "/alerts?": () => page(resolved ? [] : [event]),
    });
    render(<AlertsView />);
    expect(await screen.findByTestId("alert-row")).toHaveTextContent("trace_error_rate");
    expect(screen.getByTestId("alert-row")).toHaveTextContent("0.600");
    fireEvent.click(screen.getByRole("button", { name: "Resolve" }));
    await waitFor(() => expect(screen.queryByTestId("alert-row")).not.toBeInTheDocument());
    expect(calls.some((c) => c.url.includes("/alerts/a1/resolve") && c.init?.method === "POST")).toBe(true);
  });

  it("evaluates rules and reports the result", async () => {
    mockFetch({
      "/alerts/evaluate": () => jsonResponse({ fired: 1, rules: [{ rule_id: "r1", name: "errors", state: "firing", samples: 10, value: 0.6 }] }),
      "/alerts/rules": () => page([]),
      "/alerts?": () => page([]),
    });
    render(<AlertsView />);
    fireEvent.click(screen.getByRole("button", { name: /evaluate rules now/i }));
    expect(await screen.findByTestId("evaluation-result")).toHaveTextContent(/fired 1 alert/i);
    expect(screen.getByTestId("evaluation-result")).toHaveTextContent(/errors: firing/);
  });

  it("validates the rule form client-side before posting", async () => {
    const { calls } = mockFetch({ "/alerts/rules": () => page([]), "/alerts?": () => page([]) });
    render(<AlertsView />);
    await screen.findAllByTestId("empty-state");
    fireEvent.click(screen.getByRole("button", { name: /create rule/i }));
    expect(await screen.findByText(/name is required/i)).toBeInTheDocument();
    expect(calls.filter((c) => c.init?.method === "POST")).toHaveLength(0);
  });

  it("submits a valid rule with numeric fields", async () => {
    const { calls } = mockFetch({ "/alerts/rules": () => page([]), "/alerts?": () => page([]) });
    render(<AlertsView />);
    await screen.findAllByTestId("empty-state");
    await userEvent.type(screen.getByLabelText("Name"), "errors");
    fireEvent.click(screen.getByRole("button", { name: /create rule/i }));
    await waitFor(() => expect(calls.some((c) => c.init?.method === "POST")).toBe(true));
    const post = calls.find((c) => c.init?.method === "POST")!;
    expect(JSON.parse(String(post.init?.body))).toMatchObject({ name: "errors", metric: "trace_error_rate", operator: ">", threshold: 0.1, window_minutes: 60, min_samples: 10 });
  });

  it("surfaces a server-side validation error", async () => {
    mockFetch({
      "/alerts/rules": () => errorResponse(500, "internal", "boom"),
      "/alerts?": () => page([]),
    });
    render(<AlertsView />);
    expect(await screen.findByRole("alert")).toHaveTextContent(/request failed/i);
  });
});
