import { act, renderHook, waitFor } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import { ApiError } from "./api";
import { useResource } from "./useResource";

describe("useResource", () => {
  it("goes loading -> data", async () => {
    const { result } = renderHook(() => useResource("k", async () => 42));
    expect(result.current.loading).toBe(true);
    await waitFor(() => expect(result.current.data).toBe(42));
    expect(result.current.loading).toBe(false);
  });

  it("surfaces errors as ApiError and can retry", async () => {
    const fn = vi.fn().mockRejectedValueOnce(new ApiError(500, "boom", "bad")).mockResolvedValueOnce("ok");
    const { result } = renderHook(() => useResource("k", fn));
    await waitFor(() => expect(result.current.error?.code).toBe("boom"));
    act(() => result.current.reload());
    await waitFor(() => expect(result.current.data).toBe("ok"));
    expect(result.current.error).toBeUndefined();
  });

  it("keeps previous data while refreshing the same key", async () => {
    let n = 0;
    const { result } = renderHook(() => useResource("k", async () => ++n));
    await waitFor(() => expect(result.current.data).toBe(1));
    act(() => result.current.reload());
    expect(result.current.data).toBe(1);
    expect(result.current.refreshing).toBe(true);
    await waitFor(() => expect(result.current.data).toBe(2));
  });

  it("does not fetch when key is null", () => {
    const fn = vi.fn();
    const { result } = renderHook(() => useResource(null, fn));
    expect(fn).not.toHaveBeenCalled();
    expect(result.current.loading).toBe(false);
  });
});
