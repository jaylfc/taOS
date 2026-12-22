import { useEffect, useState } from "react";

/** Whether the signed-in person is an administrator; null until the server says.
 *  The server enforces this itself: it only decides what the app offers. */
export function useIsAdmin(): boolean | null {
  const [isAdmin, setIsAdmin] = useState<boolean | null>(null);
  useEffect(() => {
    let cancelled = false;
    (async () => {
      try {
        const res = await fetch("/auth/status", { credentials: "include" });
        if (!res.ok) return;
        const data = await res.json();
        if (!cancelled) setIsAdmin(!!data?.user?.is_admin);
      } catch {
        /* stays unknown: no admin controls are offered */
      }
    })();
    return () => {
      cancelled = true;
    };
  }, []);
  return isAdmin;
}
