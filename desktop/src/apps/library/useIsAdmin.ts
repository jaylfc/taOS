import { useCallback, useEffect, useState } from "react";

/** Whether the signed-in person administers this install.
 *
 *  `isAdmin` is null until the server says. If it cannot be asked, `failed` is
 *  true and `retry` asks again. The server enforces this itself: it only
 *  decides what the app offers. */
export function useIsAdmin(): { isAdmin: boolean | null; failed: boolean; retry: () => void } {
  const [isAdmin, setIsAdmin] = useState<boolean | null>(null);
  const [failed, setFailed] = useState(false);
  const [attempt, setAttempt] = useState(0);
  useEffect(() => {
    let cancelled = false;
    (async () => {
      try {
        const res = await fetch("/auth/status", { credentials: "include" });
        if (!res.ok) throw new Error(`auth status ${res.status}`);
        const data = await res.json();
        // A single-password install has no accounts: its one user is the owner.
        if (!cancelled) setIsAdmin(!!(data?.user?.is_admin || data?.user?.legacy));
      } catch {
        if (!cancelled) setFailed(true);
      }
    })();
    return () => {
      cancelled = true;
    };
  }, [attempt]);
  const retry = useCallback(() => {
    setFailed(false);
    setAttempt((n) => n + 1);
  }, []);
  return { isAdmin, failed, retry };
}
