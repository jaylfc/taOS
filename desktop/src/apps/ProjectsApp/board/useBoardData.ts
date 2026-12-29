import { useCallback, useEffect, useState } from "react";
import { projectsApi } from "../../../lib/projects";
import type { ProjectElement } from "../../../lib/projects";
import type { Task } from "./types";
import type { BoardLiveEvent } from "./useBoardLive";

// The status line and the wait to be checked belong to the claim. The server
// drops them when the claim ends and sends no second event, so the board does too.
const NO_CLAIM_STATE = { status_note: "", status_note_at: null, to_check_at: null };

function withPatch(task: Task, patch: Partial<Task>): Task {
  const next = { ...task, ...patch };
  const ended = next.status !== task.status || next.claimed_by !== task.claimed_by;
  return ended ? { ...next, ...NO_CLAIM_STATE } : next;
}

export function useBoardData(projectId: string) {
  const [tasks, setTasks] = useState<Task[]>([]);
  const [elements, setElements] = useState<ProjectElement[]>([]);
  const [loading, setLoading] = useState(true);
  const [refreshKey, setRefreshKey] = useState(0);
  const [failed, setFailed] = useState(false);

  const refresh = useCallback(() => {
    setRefreshKey((k) => k + 1);
  }, []);

  useEffect(() => {
    let cancelled = false;
    setLoading(true);
    (async () => {
      try {
      const [open, claimed, closed, quarantined, parked, els] = await Promise.all([
        projectsApi.tasks.list(projectId, "open"),
        projectsApi.tasks.list(projectId, "claimed"),
        projectsApi.tasks.list(projectId, "closed"),
        projectsApi.tasks.list(projectId, "quarantined").catch(() => [] as any[]),
        projectsApi.tasks.list(projectId, "parked").catch(() => [] as any[]),
        projectsApi.elements.list(projectId).catch(() => [] as ProjectElement[]),
      ]);
      if (!cancelled) {
        const seen = new Set<string>();
        const all = [...open, ...claimed, ...closed, ...quarantined, ...parked].filter(t => {
          if (seen.has(t.id)) return false;
          seen.add(t.id);
          return true;
        });
        setTasks(all as unknown as Task[]);
        setElements(els);
        setLoading(false);
        setFailed(false);
      }
      } catch (err) {
        console.error("loading the board failed", err);
        // what was loaded before stays on screen
        if (!cancelled) { setLoading(false); setFailed(true); }
      }
    })();
    return () => { cancelled = true; };
  }, [projectId, refreshKey]);

  const applyEvent = useCallback((e: BoardLiveEvent) => {
    setTasks(prev => {
      const p = e.payload as Record<string, any>;
      switch (e.kind) {
        case "task.created":
          if (prev.find(t => t.id === p.id)) return prev;
          return [...prev, p.task as Task];
        case "task.updated":
          return prev.map(t => t.id === p.id ? withPatch(t, p.patch as Partial<Task>) : t);
        case "task.claimed":
          return prev.map(t => t.id === p.id ? { ...t, status: "claimed", claimed_by: p.claimed_by ?? null, ...NO_CLAIM_STATE } : t);
        case "task.released":
          return prev.map(t => t.id === p.id ? { ...t, status: "open", claimed_by: null, ...NO_CLAIM_STATE } : t);
        case "task.closed":
          return prev.map(t => t.id === p.id ? { ...t, status: "closed", closed_by: p.closed_by ?? null, ...NO_CLAIM_STATE } : t);
        case "task.deleted":
          return prev.filter(t => t.id !== p.id);
        case "task.quarantined":
          return prev.map(t => t.id === p.id ? {
            ...t,
            status: "quarantined",
            ...NO_CLAIM_STATE,
            strike_count: typeof p.strike_count === "number" ? p.strike_count : (t.strike_count ?? 0),
            latest_strike: p.latest_strike ?? t.latest_strike ?? null,
          } : t);
        case "task.parked":
          // Parking is terminal and clears the claim server-side; mirror that
          // here so the card leaves its old column without a refetch.
          return prev.map(t => t.id === p.id ? { ...t, status: "parked", claimed_by: null, claimed_at: null, ...NO_CLAIM_STATE } : t);
        case "task.unquarantined":
          return prev.map(t => t.id === p.id ? { ...t, status: "open", claimed_by: null, strike_count: undefined, latest_strike: null, ...NO_CLAIM_STATE } : t);
        default:
          return prev;
      }
    });
  }, []);

  return { tasks, elements, loading, failed, setTasks, applyEvent, refresh };
}
