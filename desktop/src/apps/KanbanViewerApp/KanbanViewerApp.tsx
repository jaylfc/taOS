import { useCallback, useEffect, useRef, useState } from "react";
import { AlertTriangle, WifiOff } from "lucide-react";
import { Button } from "@/components/ui";
import type { ProjectTask } from "@/lib/projects";
import {
  fetchTaskAggregate,
  fetchProjectTasks,
  type ProjectTaskAggregateItem,
} from "@/lib/kanban-aggregate";
import { useGlobalBoardLive } from "./useGlobalBoardLive";

// Kanban Viewer (S2). A READ-ONLY, cross-project board surface. It renders every
// active project's tasks grouped into status columns, loaded from the S1 aggregate
// read, and stays live off the OS event stream: a `projects.task.changed` frame for
// a project re-reads just that project's slice. There is deliberately no claim /
// release / close affordance here (that is the ProjectsApp board's job); the viewer
// is a wall display.
//
// The one piece of UI S2 owns that a happy-path test cannot reach is the STALE flag:
// when the stream drops, the viewer must say so rather than quietly show a frozen
// board (red test 2).

const STATUS_COLUMNS: { key: ProjectTask["status"]; label: string }[] = [
  { key: "open", label: "Open" },
  { key: "claimed", label: "Claimed" },
  { key: "parked", label: "Parked" },
  { key: "quarantined", label: "Quarantined" },
];

type AggregateState =
  | { phase: "loading" }
  | { phase: "ready"; items: ProjectTaskAggregateItem[] }
  | { phase: "error"; message: string };

export function KanbanViewerApp({ windowId: _windowId }: { windowId: string }) {
  const [state, setState] = useState<AggregateState>({ phase: "loading" });
  // The projects whose slice is currently in flight, so a burst of events for the
  // same project coalesces into one refetch.
  const inflightRef = useRef<Set<string>>(new Set());
  const mountedRef = useRef(true);

  useEffect(() => {
    mountedRef.current = true;
    return () => {
      mountedRef.current = false;
    };
  }, []);

  const loadAll = useCallback(async () => {
    try {
      const agg = await fetchTaskAggregate();
      if (mountedRef.current) setState({ phase: "ready", items: agg.items });
    } catch (err) {
      if (mountedRef.current) {
        setState({
          phase: "error",
          message: err instanceof Error ? err.message : String(err),
        });
      }
    }
  }, []);

  // Scoped refetch: re-read ONE project's slice after a live event for it.
  const refetchProject = useCallback(
    async (projectId: string) => {
      if (inflightRef.current.has(projectId)) return;
      inflightRef.current.add(projectId);
      try {
        const tasks = await fetchProjectTasks(projectId);
        if (!mountedRef.current) return;
        setState((prev) => {
          if (prev.phase !== "ready") return prev;
          const items = prev.items.map((item) =>
            item.project_id === projectId
              ? { ...item, tasks }
              : item,
          );
          return { phase: "ready", items };
        });
      } catch {
        // A failed scoped refetch is non-fatal: the next event (or the next load)
        // will reconcile. The stale flag covers the case where the whole stream is
        // down, which is what the user needs to see.
      } finally {
        inflightRef.current.delete(projectId);
      }
    },
    [],
  );

  const { stale } = useGlobalBoardLive({
    onTaskChanged: (frame) => {
      if (frame.project_id) void refetchProject(frame.project_id);
    },
  });

  useEffect(() => {
    void loadAll();
  }, [loadAll]);

  if (state.phase === "loading") {
    return (
      <div className="flex h-full items-center justify-center p-4 text-sm text-neutral-400">
        Loading board…
      </div>
    );
  }

  if (state.phase === "error") {
    return (
      <div className="flex h-full flex-col items-center justify-center gap-3 p-6 text-center">
        <AlertTriangle className="h-8 w-8 text-red-500" aria-hidden="true" />
        <p className="text-sm text-red-400" role="alert">
          Could not load the board: {state.message}
        </p>
        <Button onClick={() => void loadAll()}>Retry</Button>
      </div>
    );
  }

  return (
    <div className="flex h-full flex-col">
      {stale && (
        <div
          role="status"
          data-testid="stale-banner"
          className="flex items-center gap-2 border-b border-amber-700 bg-amber-950 px-3 py-2 text-xs text-amber-300"
        >
          <WifiOff className="h-4 w-4 shrink-0" aria-hidden="true" />
          <span>Live updates disconnected; showing the last known board.</span>
          <Button
            className="ml-auto"
            size="sm"
            variant="outline"
            onClick={() => void loadAll()}
          >
            Refresh now
          </Button>
        </div>
      )}
      <div className="flex-1 overflow-auto p-3">
        {state.items.length === 0 ? (
          <div className="flex h-full items-center justify-center text-sm text-neutral-500">
            No active projects to show.
          </div>
        ) : (
          <div className="space-y-4">
            {state.items.map((project) => (
              <ProjectBoardSection key={project.project_id} project={project} />
            ))}
          </div>
        )}
      </div>
    </div>
  );
}

function ProjectBoardSection({
  project,
}: {
  project: ProjectTaskAggregateItem;
}) {
  return (
    <section data-testid={`project-${project.project_id}`}>
      <h2 className="mb-2 text-sm font-semibold text-neutral-200">
        {project.name ?? project.slug ?? project.project_id}
      </h2>
      <div className="grid grid-cols-2 gap-2 md:grid-cols-4">
        {STATUS_COLUMNS.map((col) => {
          const tasks = project.tasks.filter((t) => t.status === col.key);
          return (
            <div
              key={col.key}
              className="rounded-md border border-neutral-800 bg-neutral-900/40 p-2"
            >
              <div className="mb-1 flex items-center justify-between text-xs text-neutral-400">
                <span>{col.label}</span>
                <span className="tabular-nums">{tasks.length}</span>
              </div>
              <ul className="space-y-1">
                {tasks.map((task) => (
                  <li
                    key={task.id}
                    data-testid={`task-${task.id}`}
                    className="truncate rounded bg-neutral-800/60 px-2 py-1 text-xs text-neutral-200"
                    title={task.title}
                  >
                    {task.title}
                  </li>
                ))}
              </ul>
            </div>
          );
        })}
      </div>
    </section>
  );
}