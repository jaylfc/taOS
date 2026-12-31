import { useState, useEffect, useCallback, useRef } from "react";
import { fetchLatestFrameworks, LatestVersion } from "@/lib/framework-api";
import { fetchTaosAgentConfig } from "@/lib/taos-agent-api";
import { useRefreshOnFocus } from "@/hooks/use-refresh-on-focus";
import { useOsEvents } from "@/hooks/use-os-events";
import { type Agent, type DiskState, type ArchivedAgent, type GuestAgent } from "./types";
import { fetchLiveContainerStates, applyLiveState } from "./live-state";

/**
 * OS-event kinds that mean "an agent's status or membership changed". The app
 * subscribes to exactly these (tsk-g4ad2b / jaylfc/taOS#2094) so the shared
 * useOsEvents stream is filtered server-side to just what this view renders.
 * Kept as a module constant so the kinds list has one source of truth.
 */
const AGENT_EVENT_KINDS = [
  "agent.status_changed",
  "agent.created",
  "agent.deleted",
  "agent.archived",
  "agent.restored",
];


export function useAgentsData() {
  const [agents, setAgents] = useState<Agent[]>([]);
  const [guests, setGuests] = useState<GuestAgent[]>([]);
  const [archived, setArchived] = useState<ArchivedAgent[]>([]);
  const [loading, setLoading] = useState(true);
  const [failed, setFailed] = useState(false);
  const [diskStates, setDiskStates] = useState<Record<string, DiskState>>({});
  const [latestByFramework, setLatestByFramework] = useState<Record<string, LatestVersion>>({});
  // Hydrate the taOS agent stub with live model info (display only; the detail
  // panel fetches its own config on open). Shown as the model indicator line on
  // the system agent's card; failures are silently ignored.
  const [taosModel, setTaosModel] = useState<string | undefined>(undefined);
    const [pendingRequestCount, setPendingRequestCount] = useState(0);
  const [isAdmin, setIsAdmin] = useState(false);
  const [ownsAgent, setOwnsAgent] = useState(false);

  // several reads can run at once: an answer older than the one on screen is dropped
  const asked = useRef(0);
  const shown = useRef(0);
  const fetchAgents = useCallback(async () => {
    const at = ++asked.current;
    try {
      const [res, live] = await Promise.all([
        fetch("/api/agents?include_guests=1"),
        fetchLiveContainerStates(),
      ]);
      const isJson = (res.headers.get("content-type") ?? "").includes("application/json");
      const data = res.ok && isJson ? await res.json() : null;
      if (at < shown.current) return;
      if (Array.isArray(data)) {
        shown.current = at;
        const rows = data as Record<string, unknown>[];
        setGuests(
          rows
            .filter((a) => a.guest === true)
            .map((g) => ({
              name: String(g.name ?? "unknown"),
              canonical_id: g.canonical_id ? String(g.canonical_id) : undefined,
              handle: g.handle ? String(g.handle) : undefined,
              guest: true as const,
            }))
        );
        setAgents(
          rows
            .filter((a) => a.guest !== true)
            .map((a) => ({
              name: String(a.name ?? "unknown"),
              display_name: a.display_name ? String(a.display_name) : undefined,
              host: String(a.host ?? "localhost"),
              device_id: a.device_id as string | null | undefined,
              device_name: a.device_name as string | null | undefined,
              is_controller: a.is_controller as boolean | null | undefined,
              color: String(a.color ?? "#3b82f6"),
              emoji: a.emoji ? String(a.emoji) : undefined,
              status: String(a.status ?? "stopped") as Agent["status"],
              vectors: typeof a.vectors === "number" ? a.vectors : undefined,
              framework: a.framework ? String(a.framework) : undefined,
              model: a.model ? String(a.model) : undefined,
              paused: Boolean(a.paused),
              on_worker_failure: (a.on_worker_failure as Agent["on_worker_failure"]) ?? "pause",
              fallback_models: Array.isArray(a.fallback_models) ? (a.fallback_models as string[]) : [],
              kv_cache_quant_k: a.kv_cache_quant_k ? String(a.kv_cache_quant_k) : (a.kv_cache_quant ? String(a.kv_cache_quant) : "fp16"),
              kv_cache_quant_v: a.kv_cache_quant_v ? String(a.kv_cache_quant_v) : (a.kv_cache_quant ? String(a.kv_cache_quant) : "fp16"),
              kv_cache_quant_boundary_layers: typeof a.kv_cache_quant_boundary_layers === "number" ? a.kv_cache_quant_boundary_layers : 0,
              framework_version_sha: a.framework_version_sha != null ? String(a.framework_version_sha) : null,
              migrated_to_v2_personas: Boolean(a.migrated_to_v2_personas),
              permissions: (a.permissions as Agent["permissions"]) ?? undefined,
            }))
            .map((agent: Agent) => applyLiveState(agent, live[agent.name]))
        );
        setLoading(false);
        setFailed(false);
        return;
      }
    } catch { /* fall through */ }
    if (at < shown.current) return;
    // Unknown is not empty: keep the list from before and say what happened.
    setFailed(true);
    setLoading(false);
  }, []);

  const fetchArchived = useCallback(async () => {
    try {
      const res = await fetch("/api/agents/archived");
      if (!res.ok) {
        console.warn(`fetchArchived: ${res.status} ${res.statusText}`);
        return;
      }
      const ct = res.headers.get("content-type") ?? "";
      if (!ct.includes("application/json")) {
        console.warn("fetchArchived: response not JSON, content-type:", ct);
        return;
      }
      const data = await res.json();
      if (Array.isArray(data)) {
        setArchived(data as ArchivedAgent[]);
      }
    } catch (err) {
      // Surface the failure in DevTools so a silent empty-archived list
      // isn't mistaken for "no archived agents". UI keeps prior state.
      console.warn("fetchArchived: network/parse error", err);
    }
  }, []);

  const fetchAuthStatus = useCallback(async () => {
    try {
      const res = await fetch("/auth/status", { credentials: "include" });
      if (res.ok) {
        const data = await res.json();
        setIsAdmin(!!data?.user?.is_admin);
      }
    } catch { /* ignore */ }
  }, []);

  const fetchRegistry = useCallback(async () => {
    try {
      const res = await fetch("/api/agents/registry");
      if (!res.ok) {
        setOwnsAgent(false);
        return;
      }
      const ct = res.headers.get("content-type") ?? "";
      if (!ct.includes("application/json")) {
        setOwnsAgent(false);
        return;
      }
      const data = await res.json();
      setOwnsAgent(Array.isArray(data) ? data.length > 0 : false);
    } catch {
      setOwnsAgent(false);
    }
  }, []);

  /** `full` replaces the lot, dropping agents that are gone; without it only
   *  the named agents are read again and the others keep their warning. */
  const fetchDiskStates = useCallback(async (agentNames: string[], full = false) => {
    if (agentNames.length === 0) return;
    const results = await Promise.allSettled(
      agentNames.map(async (name) => {
        const res = await fetch(`/api/agents/${encodeURIComponent(name)}/disk`, {
          headers: { Accept: "application/json" },
        });
        if (!res.ok) return null;
        const ct = res.headers.get("content-type") ?? "";
        if (!ct.includes("application/json")) return null;
        const data: DiskState = await res.json();
        return { name, data };
      })
    );
    const next: Record<string, DiskState> = {};
    for (const r of results) {
      // Explicit nullness + structural check: the inner map can return
      // null (when !res.ok or content-type mismatch), and we also guard
      // against malformed data missing the expected fields. Without the
      // shape check, AgentRow would deref undefined fields on render.
      if (
        r.status === "fulfilled" &&
        r.value !== null &&
        r.value !== undefined &&
        typeof r.value.name === "string" &&
        r.value.data
      ) {
        next[r.value.name] = r.value.data;
      }
    }
    setDiskStates((prev) => {
      if (full) return next;
      const kept = { ...prev };
      for (const name of agentNames) delete kept[name];
      return { ...kept, ...next };
    });
  }, []);

  // Listen for agent-resumed events from the notification toast
  useEffect(() => {
    const handler = () => fetchAgents();
    window.addEventListener("taos:agent-resumed", handler);
    return () => window.removeEventListener("taos:agent-resumed", handler);
  }, [fetchAgents]);

  useEffect(() => {
    fetchLatestFrameworks().then(setLatestByFramework).catch(() => {});
    fetchTaosAgentConfig().then((cfg) => setTaosModel(cfg.model ?? undefined)).catch(() => {});
  }, []);


  // Fetch disk states whenever agent list changes
  useEffect(() => {
    if (agents.length > 0) {
      fetchDiskStates(agents.map((a) => a.name), true);
    }
  }, [agents, fetchDiskStates]);

  useEffect(() => {
    fetchAgents();
    fetchArchived();
    fetchAuthStatus();
    fetchRegistry();
  }, [fetchAgents, fetchArchived, fetchAuthStatus, fetchRegistry]);

  // tsk-g4ad2b (#2094): reflect agent status/membership changes live via the OS
  // event stream. The SSE frame carries only {kind, id, ts}, so on any agent
  // event we re-fetch the agent list and update state in place -- the same
  // consumer pattern NotificationsApp and DecisionsApp use, and the reason a
  // change appears without a remount. `stale` is intentionally ignored here:
  // useRefreshOnFocus below already re-fetches when the stream is back, so a
  // dropped socket is recovered rather than surfaced.
  useOsEvents(AGENT_EVENT_KINDS, () => {
    void fetchAgents();
    void fetchArchived();
  });

  useEffect(() => {
    const handler = (e: Event) => {
      const detail = (e as CustomEvent<{ count: number }>).detail;
      if (detail?.count != null) setPendingRequestCount(detail.count);
    };
    window.addEventListener("taos:scope-requests-count", handler);
    return () => window.removeEventListener("taos:scope-requests-count", handler);
  }, []);

  useRefreshOnFocus(fetchAgents);

  // Load the pending scope-request count ourselves rather than waiting for
  // RequestsPanel to report it: the panel only mounts once its tab is clicked,
  // and the app opens on Registry, so an agent's pending ask was invisible
  // until the admin happened to open the very tab the badge exists to point
  // at. Skipped for callers who cannot see the tab (the route 403s them).
  const fetchPendingRequestCount = useCallback(async () => {
    if (!isAdmin && !ownsAgent) return;
    try {
      const res = await fetch("/api/agents/scope-requests?status=pending", {
        credentials: "include",
      });
      if (!res.ok) return;
      const data = (await res.json()) as { requests?: { status?: string }[] };
      const rows = Array.isArray(data?.requests) ? data.requests : [];
      setPendingRequestCount(rows.filter((r) => r.status === "pending").length);
    } catch { /* keep the last known count */ }
  }, [isAdmin, ownsAgent]);

  useEffect(() => {
    void fetchPendingRequestCount();
  }, [fetchPendingRequestCount]);

  useRefreshOnFocus(fetchPendingRequestCount);



  return {
    agents, guests, archived, loading, failed, diskStates, latestByFramework, taosModel,
    pendingRequestCount, isAdmin, ownsAgent,
    fetchAgents, fetchArchived, fetchDiskStates,
  };
}

export type AgentsData = ReturnType<typeof useAgentsData>;
