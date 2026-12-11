import { useRef } from "react";
import { useOsEvents, resetOsEventsState, type OsEvent } from "../../hooks/use-os-events";

// The global board live layer (Kanban Viewer S2). One EventSource for the whole
// desktop, subscribed to the OS-level event stream (`/api/os/events`) filtered to
// the project-task frame. Every live update on every project's board flows through
// here, so the subscription is module-level singleton, not per app or per project:
// the stream is opened once and fan-out is per subscriber. `useOsEvents` already
// multiplexes every subscriber onto one EventSource, so stacking two
// `useGlobalBoardLive()` calls shares that one connection.
//
// The frame carries `kind / id / ts / project_id` and NO task_id (verified in the
// controller relay), so the scoped refetch happens at project granularity: the
// consumer re-reads that project's aggregate (`GET /api/projects/tasks/aggregate`,
// S1) when an event for a project it cares about arrives.

const TASK_CHANGED_KIND = "projects.task.changed";

export interface OsTaskFrame {
  kind: string;
  id?: string;
  ts?: number;
  project_id?: string;
}

export interface GlobalBoardLiveState {
  connected: boolean;
  stale: boolean;
}

export interface UseGlobalBoardLiveOptions {
  // Restrict delivered events to one project. An event for another project is
  // dropped, never routed to this viewer (RED 1). Omit to receive every project.
  projectFilter?: string;
  // Called with the raw frame for every event that passes the filter.
  onTaskChanged: (frame: OsTaskFrame) => void;
}

export interface UseGlobalBoardLiveResult extends GlobalBoardLiveState {}

function normalizeFrame(event: OsEvent): OsTaskFrame | null {
  if (!event || typeof event !== "object") return null;
  return {
    kind: event.kind,
    id: typeof event.id === "string" ? event.id : undefined,
    ts: typeof event.ts === "number" ? event.ts : undefined,
    project_id:
      typeof (event as { project_id?: unknown }).project_id === "string"
        ? ((event as { project_id?: unknown }).project_id as string)
        : undefined,
  };
}

// Test seam: `useOsEvents` is a module singleton whose connection status and
// subscriber map survive a hook unmount within a file, so tests reset it between
// cases. This delegates to the hook's own reset so the next render re-subscribes
// from a clean DISCONNECTED state.
export function resetGlobalBoardLiveState(): void {
  resetOsEventsState();
}

export function useGlobalBoardLive(
  options: UseGlobalBoardLiveOptions,
): UseGlobalBoardLiveResult {
  const { projectFilter, onTaskChanged } = options;

  // Keep the latest filter/handler in refs so the stream subscription (keyed by
  // kinds only) is not torn down when the caller re-renders with a new filter.
  const filterRef = useRef(projectFilter);
  const handlerRef = useRef(onTaskChanged);
  filterRef.current = projectFilter;
  handlerRef.current = onTaskChanged;

  const { connected, stale } = useOsEvents([TASK_CHANGED_KIND], (event) => {
    const frame = normalizeFrame(event);
    if (!frame) return;
    // Route by project. An event with no project_id cannot be scoped, so it is
    // dropped rather than broadcast into a filtered viewer.
    if (!frame.project_id) return;
    const wanted = filterRef.current;
    if (wanted !== undefined && frame.project_id !== wanted) return;
    handlerRef.current(frame);
  });

  return { connected, stale };
}

export { TASK_CHANGED_KIND };