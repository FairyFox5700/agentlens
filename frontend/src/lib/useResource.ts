"use client";

import { useCallback, useEffect, useState } from "react";
import { ApiError, toApiError } from "./api";

interface Settled<T> {
  key: string;
  id: string;
  data?: T;
  error?: ApiError;
}

export interface ResourceState<T> {
  data: T | undefined;
  error: ApiError | undefined;
  /** true until the first response for the current key has arrived */
  loading: boolean;
  /** true while a manual reload/poll is in flight and `data` still holds the previous response */
  refreshing: boolean;
  reload: () => void;
}

/**
 * Fetch a resource whenever `key` changes. `key === null` disables fetching.
 * A `reload()` keeps showing the previous data for the same key (no flicker) while refreshing.
 * `fetcher` is intentionally excluded from the effect deps: callers encode everything that matters in `key`.
 */
export function useResource<T>(key: string | null, fetcher: (signal: AbortSignal) => Promise<T>): ResourceState<T> {
  const [nonce, setNonce] = useState(0);
  const [settled, setSettled] = useState<Settled<T> | null>(null);
  const id = `${key}#${nonce}`;

  useEffect(() => {
    if (key === null) return;
    const ctrl = new AbortController();
    fetcher(ctrl.signal).then(
      (data) => {
        if (!ctrl.signal.aborted) setSettled({ key, id, data });
      },
      (err: unknown) => {
        if (ctrl.signal.aborted) return;
        setSettled({ key, id, error: toApiError(err) });
      },
    );
    return () => ctrl.abort();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [id]);

  const reload = useCallback(() => setNonce((n) => n + 1), []);
  const current = settled && settled.id === id ? settled : null;
  const sameKey = settled && settled.key === key ? settled : null;
  return {
    data: current?.data ?? (current ? undefined : sameKey?.data),
    error: current ? current.error : undefined,
    loading: key !== null && !current && !sameKey?.data,
    refreshing: key !== null && !current && !!sameKey?.data,
    reload,
  };
}
