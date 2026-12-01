import { useCallback, useEffect, useState } from 'react';
import { describeError, isAbortError } from '../utils/api';

export interface ApiResource<T> {
  /** Latest successful result; kept while a refetch is in flight, cleared on error. */
  data: T | null;
  loading: boolean;
  error: string | null;
  retry: () => void;
}

interface ResourceState<T> {
  data: T | null;
  loading: boolean;
  error: string | null;
}

/**
 * Runs `fetcher` whenever its identity changes (memoise it with `useCallback`) or `retry`
 * is called. The previous request is aborted first, so stale responses never land.
 */
export function useApiResource<T>(
  fetcher: (signal: AbortSignal) => Promise<T>,
  fallbackError: string,
): ApiResource<T> {
  const [state, setState] = useState<ResourceState<T>>({ data: null, loading: true, error: null });
  const [attempt, setAttempt] = useState(0);

  useEffect(() => {
    const controller = new AbortController();
    setState((prev) => ({ data: prev.data, loading: true, error: null }));
    fetcher(controller.signal).then(
      (data) => {
        if (!controller.signal.aborted) setState({ data, loading: false, error: null });
      },
      (err: unknown) => {
        if (controller.signal.aborted || isAbortError(err)) return;
        setState({ data: null, loading: false, error: describeError(err, fallbackError) });
      },
    );
    return () => controller.abort();
  }, [fetcher, fallbackError, attempt]);

  const retry = useCallback(() => setAttempt((n) => n + 1), []);

  return { ...state, retry };
}
