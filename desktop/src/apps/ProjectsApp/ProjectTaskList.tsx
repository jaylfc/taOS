import { useEffect, useState } from "react";
import { projectsApi, type ProjectTask } from "@/lib/projects";
import { TaskRow } from "./tasks/TaskRow";

type View = "ready" | "claimed" | "closed";

export function ProjectTaskList({ projectId }: { projectId: string }) {
  const [view, setView] = useState<View>("ready");
  const [tasks, setTasks] = useState<ProjectTask[]>([]);
  const [newTitle, setNewTitle] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [currentUserId, setCurrentUserId] = useState<string | null>(null);

  useEffect(() => {
    let cancelled = false;
    fetch("/auth/me", { credentials: "include" })
      .then((r) => (r.ok ? r.json() : null))
      .then((u) => {
        const id = u?.user?.id ?? u?.id;
        if (!cancelled && id) setCurrentUserId(id);
      })
      .catch(() => {});
    return () => {
      cancelled = true;
    };
  }, []);

  const refresh = async () => {
    try {
      if (view === "ready") setTasks(await projectsApi.tasks.ready(projectId));
      else if (view === "claimed") setTasks(await projectsApi.tasks.list(projectId, "claimed"));
      else setTasks(await projectsApi.tasks.list(projectId, "closed"));
      setError(null);
    } catch (e) {
      setError(String(e));
    }
  };
  useEffect(() => {
    refresh();
  }, [projectId, view]);

  useEffect(() => {
    const onRefresh = (e: Event) => {
      const detail = (e as CustomEvent).detail;
      if (detail?.projectId === projectId) refresh();
    };
    window.addEventListener("projects:tasks-refresh", onRefresh);
    return () => window.removeEventListener("projects:tasks-refresh", onRefresh);
  }, [projectId, view]);

  const create = async (e: React.FormEvent) => {
    e.preventDefault();
    const title = newTitle.trim();
    if (!title) return;
    try {
      await projectsApi.tasks.create(projectId, { title });
      setNewTitle("");
      setError(null);
      refresh();
    } catch (err) {
      setError(String(err));
    }
  };

  const claim = async (taskId: string) => {
    if (!currentUserId) return;
    try {
      await projectsApi.tasks.claim(projectId, taskId, currentUserId);
      setError(null);
      await refresh();
    } catch (err) {
      setError(String(err));
    }
  };

  const release = async (taskId: string) => {
    if (!currentUserId) return;
    try {
      await projectsApi.tasks.release(projectId, taskId, currentUserId);
      setError(null);
      await refresh();
    } catch (err) {
      setError(String(err));
    }
  };

  const close = async (taskId: string) => {
    if (!currentUserId) return;
    try {
      await projectsApi.tasks.close(projectId, taskId, currentUserId);
      setError(null);
      await refresh();
    } catch (err) {
      setError(String(err));
    }
  };

  // Closed view filters older than 7 days client-side per spec default.
  const visible =
    view === "closed"
      ? tasks.filter((t) => (t.closed_at ?? 0) >= Date.now() / 1000 - 7 * 86400)
      : tasks;

  return (
    <section className="mx-auto w-full max-w-3xl">
      <nav role="tablist" aria-label="Task view" className="mb-3 flex w-max gap-1 rounded-full bg-shell-surface-active p-[3px]">
        {(["ready", "claimed", "closed"] as View[]).map((v) => (
          <button
            key={v}
            type="button"
            role="tab"
            aria-selected={view === v}
            onClick={() => setView(v)}
            className={`h-[30px] rounded-full px-3.5 text-[13px] font-semibold capitalize max-md:h-11 ${
              view === v ? "bg-shell-bg" : "text-shell-text/70"
            }`}
          >
            {v}
          </button>
        ))}
      </nav>

      <form onSubmit={create} className="flex flex-col gap-2 mb-3 md:flex-row md:items-center md:gap-2">
        <input
          aria-label="New task title"
          value={newTitle}
          onChange={(e) => setNewTitle(e.target.value)}
          placeholder="Add a task…"
          className="h-9 w-full rounded-full bg-shell-surface-active px-4 text-sm max-md:h-11 md:flex-1"
        />
        <button type="submit" className="h-9 rounded-full bg-accent px-5 text-[13px] font-semibold text-on-accent max-md:h-11">
          Add
        </button>
      </form>

      {error && <div role="alert" className="text-shell-danger text-xs mb-2">{error}</div>}

      <ul className="m-0 list-none divide-y divide-shell-border rounded-[20px] bg-shell-surface px-[18px] py-0.5" aria-label={`${view} tasks`}>
        {visible.map((t) => {
          const mine = view === "claimed" && !!currentUserId && t.claimed_by === currentUserId;
          return (
            <TaskRow
              key={t.id}
              task={t}
              onClaim={view === "ready" ? () => claim(t.id) : undefined}
              canClaim={!!currentUserId}
              onRelease={mine ? () => release(t.id) : undefined}
              onClose={mine ? () => close(t.id) : undefined}
            />
          );
        })}
        {visible.length === 0 && <li className="py-3 text-sm text-shell-text/70">No tasks.</li>}
      </ul>
    </section>
  );
}
