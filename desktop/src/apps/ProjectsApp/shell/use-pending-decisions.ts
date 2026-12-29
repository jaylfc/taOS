import { useCallback, useEffect, useRef, useState } from "react";
import { useOsEvents } from "@/hooks/use-os-events";

export interface PendingDecision {
  id: string;
  project_id?: string | null;
  from_agent: string;
  question: string;
}

/** The most the route gives in one answer. */
const LIMIT = 500;

async function ask(filter = ""): Promise<PendingDecision[]> {
  const r = await fetch(`/api/decisions?status=pending&limit=${LIMIT}${filter}`);
  if (!r.ok) throw new Error(`decisions: ${r.status}`);
  const data = await r.json();
  const rows = Array.isArray(data) ? data : data?.items;
  if (!Array.isArray(rows)) throw new Error("decisions: no list");
  return rows;
}

/** The questions that wait for an answer: one request for all projects, and one
 *  per project when that answer is full and so may leave older ones out.
 *  `projectIds` is `null` until the projects are known. `items` is `null` while
 *  unknown: a failed read is not "nothing waits". */
export function usePendingDecisions(projectIds: string[] | null) {
  const [items, setItems] = useState<PendingDecision[] | null>(null);
  const latest = useRef(0);
  const ids = projectIds?.join(",");

  const read = useCallback(async () => {
    if (ids === undefined) return;
    const mine = ++latest.current;
    let next: PendingDecision[] | null;
    try {
      next = await ask();
      if (next.length >= LIMIT) {
        const each = ids.split(",").filter(Boolean).map((id) => ask(`&project_id=${encodeURIComponent(id)}`));
        next = (await Promise.all(each)).flat();
      }
    } catch {
      next = null;
    }
    if (mine === latest.current) setItems(next);
  }, [ids]);

  useEffect(() => { void read(); }, [read]);
  // answered or taken back anywhere, also in a window inside this page
  useOsEvents(["decision.answered", "decision.withdrawn"], () => { void read(); });
  return { items, read };
}
