import { useCallback, useEffect, useRef, useState } from "react";
import { whyOf, type Why } from "./api";

export interface Read<T> {
  /** The last good answer for this key. */
  data?: T;
  loading: boolean;
  /** Why the last attempt failed. */
  error?: Why;
  reload: () => void;
  put: (data: T) => void;
}

/** One answer for one key. A late answer for an earlier key or attempt is
 *  dropped, and a failed re-read keeps what was last read. Nothing is asked
 *  while the key is null. */
export function useRead<T>(key: string | null, read: () => Promise<T>, onRefused?: () => void,
  onData?: (data: T, key: string) => void): Read<T> {
  const [state, setState] = useState<{ key: string | null; data?: T; loading: boolean; error?: Why }>(
    { key: null, loading: false });
  const turn = useRef(0);
  const latest = useRef({ read, onRefused, onData });
  latest.current = { read, onRefused, onData };

  const load = useCallback((of: string) => {
    const mine = ++turn.current;
    setState((s) => (s.key === of ? { ...s, loading: true } : { key: of, loading: true }));
    latest.current.read().then(
      (data) => {
        if (mine !== turn.current) return;
        setState({ key: of, data, loading: false });
        latest.current.onData?.(data, of);
      },
      (e) => {
        if (mine !== turn.current) return;
        const error = whyOf(e);
        setState((s) => ({ ...s, key: of, loading: false, error }));
        if (error === "refused") latest.current.onRefused?.();
      },
    );
  }, []);

  useEffect(() => {
    if (key === null) return;
    load(key);
    return () => { turn.current += 1; };
  }, [key, load]);

  const current = key !== null && state.key === key;
  return {
    data: current ? state.data : undefined,
    loading: key !== null && (!current || state.loading),
    error: current ? state.error : undefined,
    reload: useCallback(() => { if (key !== null) load(key); }, [key, load]),
    put: useCallback((data: T) => {
      turn.current += 1;
      setState({ key, data, loading: false });
    }, [key]),
  };
}
