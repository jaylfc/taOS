import { useCallback, useEffect, useRef, useState } from "react";
import { SESSION_EXPIRED_EVENT } from "@/lib/auth-guard";

export type Who =
  | { state: "asking" | "failed" | "out" }
  | { state: "in"; id: string; admin: boolean };

/** Who is signed in. Asked when the window opens, comes back into view or a
 *  request is turned away, so nothing of one person stays for another. */
export function useWho() {
  const [who, setWho] = useState<Who>({ state: "asking" });
  const turn = useRef(0);
  const ask = useCallback(async () => {
    const mine = ++turn.current;
    let next: Who = { state: "failed" };
    try {
      const res = await fetch("/auth/status", { credentials: "include" });
      if (res.ok) {
        const body = await res.json();
        const user = body?.authenticated === false ? null : body?.user;
        next = user
          ? { state: "in", id: String(user.id ?? user.username ?? ""), admin: !!user.is_admin }
          : { state: "out" };
      }
    } catch { /* said on the page */ }
    if (mine !== turn.current) return;
    // a failed second look does not throw away what a good one said
    setWho((was) => (next.state === "failed" && was.state === "in" ? was : next));
  }, []);

  useEffect(() => {
    void ask();
    const back = () => { if (document.visibilityState !== "hidden") void ask(); };
    const expired = () => { setWho({ state: "asking" }); void ask(); };
    window.addEventListener("focus", back);
    document.addEventListener("visibilitychange", back);
    window.addEventListener(SESSION_EXPIRED_EVENT, expired);
    return () => {
      turn.current += 1;
      window.removeEventListener("focus", back);
      document.removeEventListener("visibilitychange", back);
      window.removeEventListener(SESSION_EXPIRED_EVENT, expired);
    };
  }, [ask]);

  const retry = useCallback(() => { setWho({ state: "asking" }); void ask(); }, [ask]);
  return { who, retry };
}
