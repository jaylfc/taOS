import { useCallback, useEffect, useRef, useState } from "react";
import { call, list } from "./api";
import { useSorting } from "./sort-store";
import type { Agent, Capabilities, CatalogStats, Endpoint, MemoryModel, Stats } from "./types";
import { useRead } from "./use-read";

/** What the side column and the overview show. Read once, again on request,
 *  after a sort, and when the window comes back after half a minute. No polling. */
export function useMemoryData(admin: boolean, onRefused: () => void) {
  const ofAdmin = <T,>(url: string) => [admin ? url : null, () => call<T>(url), onRefused] as const;
  const caps = useRead<Capabilities>(...ofAdmin<Capabilities>("/api/memory/backend/capabilities"));
  const stats = useRead<Stats>(...ofAdmin<Stats>("/api/memory/stats"));
  const endpoint = useRead<Endpoint>(...ofAdmin<Endpoint>("/api/settings/memory-url"));
  // A refusal stands until a read succeeds: a later failure does not lift it.
  const [sessionsRefused, setSessionsRefused] = useState(false);
  const catalog = useRead<CatalogStats>("catalog", () => call<CatalogStats>("/api/memory/catalog/stats"),
    () => setSessionsRefused(true), () => setSessionsRefused(false));
  const agents = useRead<Agent[]>("agents", () => list<Agent>("/api/agents"));
  const model = useRead<MemoryModel>("model", () => call<MemoryModel>("/api/memory/model"));

  const reads = [caps, stats, endpoint, catalog, agents, model];
  const at = useRef(Date.now());
  const all = useRef(reads);
  all.current = reads;
  const refresh = useCallback(() => {
    at.current = Date.now();
    all.current.forEach((r) => r.reload());
  }, []);

  useEffect(() => {
    const back = () => { if (Date.now() - at.current > 30_000) refresh(); };
    window.addEventListener("focus", back);
    return () => window.removeEventListener("focus", back);
  }, [refresh]);

  const finished = useSorting((s) => s.finished);
  const seen = useRef(finished);
  useEffect(() => {
    if (finished === seen.current) return;
    seen.current = finished;
    refresh();
  }, [finished, refresh]);

  const has = (name: string) => {
    const list = caps.data?.capabilities;
    return !list?.length || list.includes(name);
  };

  return { caps, stats, endpoint, catalog, sessionsRefused, agents, model, refresh, has };
}

export type MemoryData = ReturnType<typeof useMemoryData>;
