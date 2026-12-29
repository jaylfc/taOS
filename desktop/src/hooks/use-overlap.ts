/** For work that overlaps: answers that come late, and saves still on their way. */
import { useCallback, useRef, useState } from "react";

/** `take(key)` when something is asked, and call what it gives when the answer
 *  is here: false when a later asking of the same key has already been answered.
 *  An answer that is of no use is asked with `false`: it is checked all the same
 *  but stands in no older answer's way. */
export function useLatest() {
  const asked = useRef(0);
  const answered = useRef<Record<string, number>>({});
  return useCallback((key = "") => {
    const mine = ++asked.current;
    return (usable = true) => {
      if (mine < (answered.current[key] ?? 0)) return false;
      if (usable) answered.current[key] = mine;
      return true;
    };
  }, []);
}

/** Which keys have a save on its way. `run` does nothing for one that has. */
export function usePending() {
  const busy = useRef(new Set<string>());
  const [, setTurn] = useState(0);
  const has = useCallback((key: string) => busy.current.has(key), []);
  const run = useCallback(async (key: string, work: () => Promise<void>) => {
    if (busy.current.has(key)) return;
    busy.current.add(key);
    setTurn((n) => n + 1);
    try {
      await work();
    } finally {
      busy.current.delete(key);
      setTurn((n) => n + 1);
    }
  }, []);
  return { has, run };
}
