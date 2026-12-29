import { useCallback, useEffect, useRef, useState, type SetStateAction } from "react";

/** One value read from the controller. Only the newest answer counts, and none
 *  after the page is gone. `failed` stays until a later read works; it is
 *  "offline" when the controller did not answer at all. */
export function useRead<T>(url: string, parse: (body: unknown) => T | null) {
  const [data, setData] = useState<T | null>(null);
  const [failed, setFailed] = useState<false | "offline" | "refused">(false);
  const [busy, setBusy] = useState(true);
  const seq = useRef(0);
  const read = useRef(parse);
  read.current = parse;

  const reload = useCallback(async () => {
    const mine = ++seq.current;
    setBusy(true);
    let next: T | null = null;
    let why: "offline" | "refused" = "offline";
    try {
      const res = await fetch(url, { credentials: "include" });
      if (mine !== seq.current) return;
      why = "refused";
      if (res.ok) next = read.current(await res.json());
    } catch { /* told through `failed` */ }
    if (mine !== seq.current) return;
    if (next !== null) setData(next);
    setFailed(next === null && why);
    setBusy(false);
  }, [url]);

  useEffect(() => {
    void reload();
    return () => { seq.current += 1; };
  }, [reload]);

  /** A value the person just set: a read still on its way must not undo it. */
  const set = useCallback((next: T | ((prev: T | null) => T)) => {
    seq.current += 1;
    setBusy(false);
    setData(next as SetStateAction<T | null>);
  }, []);

  return { data, failed, busy, reload, set };
}

/** Send a change. Answers null when it was saved, else what went wrong. */
export async function send(url: string, init: RequestInit): Promise<string | null> {
  try {
    const res = await fetch(url, init);
    if (res.ok) return null;
    const body = await res.json().catch(() => null);
    return typeof body?.error === "string" ? body.error : `Not saved: the controller answered ${res.status}.`;
  } catch {
    return "Not saved: the controller could not be reached.";
  }
}

export const isObject = (v: unknown): v is Record<string, unknown> => typeof v === "object" && v !== null && !Array.isArray(v);
