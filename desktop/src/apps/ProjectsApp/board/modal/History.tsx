import { useCallback, useEffect, useState } from "react";
import { projectsHistoryApi } from "../../../../lib/projectsHistory";
import type { ProjectTaskEvent } from "../../../../lib/projectsHistory";

export interface HistoryProps {
  projectId: string;
  taskId: string;
}

const REVERTABLE_ACTIONS = new Set([
  "task.created",
  "task.updated",
  "task.reverted",
]);

function isRevertable(ev: ProjectTaskEvent): boolean {
  return ev.field !== null && REVERTABLE_ACTIONS.has(ev.action);
}

function formatValue(v: unknown): string {
  if (v === null || v === undefined) return "(none)";
  if (typeof v === "string") return v;
  if (Array.isArray(v)) return v.join(", ");
  return JSON.stringify(v);
}

function formatTs(ts: number): string {
  try {
    return new Date(ts * 1000).toLocaleString();
  } catch {
    return String(ts);
  }
}

export function History({ projectId, taskId }: HistoryProps) {
  const [events, setEvents] = useState<ProjectTaskEvent[]>([]);
  const [error, setError] = useState<string | null>(null);
  const [reverting, setReverting] = useState<string | null>(null);

  const load = useCallback(async () => {
    try {
      const items = await projectsHistoryApi.listHistory(projectId, taskId);
      setEvents(items);
      setError(null);
    } catch (e) {
      setError(e instanceof Error ? e.message : "failed to load history");
    }
  }, [projectId, taskId]);

  useEffect(() => {
    let cancelled = false;
    (async () => {
      try {
        const items = await projectsHistoryApi.listHistory(projectId, taskId);
        if (!cancelled) {
          setEvents(items);
          setError(null);
        }
      } catch (e) {
        if (!cancelled) setError(e instanceof Error ? e.message : "failed to load history");
      }
    })();
    return () => { cancelled = true; };
  }, [projectId, taskId]);

  const revert = async (ev: ProjectTaskEvent) => {
    setReverting(ev.id);
    setError(null);
    try {
      await projectsHistoryApi.revertEvent(projectId, taskId, ev.id);
      await load();
    } catch (e) {
      setError(e instanceof Error ? e.message : "revert failed");
    } finally {
      setReverting(null);
    }
  };

  if (events.length === 0 && !error) return null;

  return (
    <section className="board-section" aria-label="History">
      <h3>History</h3>
      {error && <p role="alert" style={{ color: "var(--danger, #f66)" }}>{error}</p>}
      <ul>
        {events.map(ev => (
          <li key={ev.id} style={{ marginBottom: "0.5rem" }}>
            <div>
              <b>{ev.action}</b>
              {ev.field && <span> ({ev.field})</span>}
              <span style={{ opacity: 0.7 }}> by {ev.actor_id} ({ev.actor_kind})</span>
              <span style={{ opacity: 0.5, fontSize: "0.85em" }}> {formatTs(ev.ts)}</span>
            </div>
            {(ev.before !== null || ev.after !== null) && (
              <div style={{ fontSize: "0.9em", opacity: 0.85 }}>
                {formatValue(ev.before)} → {formatValue(ev.after)}
              </div>
            )}
            {isRevertable(ev) && (
              <button
                type="button"
                onClick={() => void revert(ev)}
                disabled={reverting === ev.id}
                aria-label={`Revert ${ev.action} on ${ev.field ?? "card"}`}
                style={{ marginTop: "0.25rem" }}
              >
                {reverting === ev.id ? "Reverting…" : "Revert"}
              </button>
            )}
          </li>
        ))}
      </ul>
    </section>
  );
}
