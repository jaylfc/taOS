import { useCallback, useEffect, useState } from "react";

export interface PendingDecision {
  id: string;
  project_id?: string | null;
  from_agent: string;
  question: string;
}

/** The questions that wait for an answer, in one request for all projects.
 *  `null` while unknown: a failed read is not "nothing waits". */
export function usePendingDecisions() {
  const [items, setItems] = useState<PendingDecision[] | null>(null);
  const read = useCallback(async () => {
    try {
      const r = await fetch("/api/decisions?status=pending");
      if (!r.ok) return setItems(null);
      const data = await r.json();
      const rows = Array.isArray(data) ? data : data?.items;
      setItems(Array.isArray(rows) ? rows : null);
    } catch {
      setItems(null);
    }
  }, []);
  useEffect(() => { void read(); }, [read]);
  return { items, read };
}
