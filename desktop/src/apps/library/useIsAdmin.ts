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
        const data = res.ok ? await res.json() : null;
        if (!cancelled) setIsAdmin(!!data?.user?.is_admin);
      } catch {
        /* unknown counts as not an admin, so the read-only note explains */
        if (!cancelled) setIsAdmin(false);
      }
    })();
    return () => {
      cancelled = true;
    };
  }, []);
  return isAdmin;
}
