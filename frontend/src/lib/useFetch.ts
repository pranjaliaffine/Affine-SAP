import { useEffect, useState } from "react";
import { ApiError } from "../api";

interface UseFetchResult<T> {
  data: T;
  loading: boolean;
  error: string | null;
}

/**
 * Fetch-on-effect with cancellation, loading, and error state — the pattern
 * shared by every catalog lookup (schemas, tables, column suggestions).
 * Pass `fetchFn: null` to skip fetching (e.g. no schema selected yet) and
 * reset straight to `fallback`.
 */
export function useFetch<T>(
  fetchFn: (() => Promise<T>) | null,
  deps: unknown[],
  fallback: T,
  errorMessage: string,
): UseFetchResult<T> {
  const [data, setData] = useState<T>(fallback);
  const [loading, setLoading] = useState(fetchFn !== null);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    if (!fetchFn) {
      setData(fallback);
      setLoading(false);
      setError(null);
      return;
    }

    let cancelled = false;
    (async () => {
      setLoading(true);
      setError(null);
      try {
        const result = await fetchFn();
        if (!cancelled) setData(result);
      } catch (err) {
        if (!cancelled) {
          setError(err instanceof ApiError ? err.message : errorMessage);
          setData(fallback);
        }
      } finally {
        if (!cancelled) setLoading(false);
      }
    })();

    return () => {
      cancelled = true;
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, deps);

  return { data, loading, error };
}
