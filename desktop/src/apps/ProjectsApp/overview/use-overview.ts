import { useCallback, useEffect, useRef, useState } from "react";
import { projectsApi, type ProjectTask } from "@/lib/projects";
import { useBoardLive } from "../board/useBoardLive";

export interface ProjectFile { name: string; path: string; is_dir: boolean; modified: number }

/** What the overview shows. `null` is unknown, never zero. */
export function useOverview(projectId: string, slug: string) {
  const [tasks, setTasks] = useState<ProjectTask[] | null>(null);
  const [failed, setFailed] = useState(false);
  const [files, setFiles] = useState<ProjectFile[] | null>(null);
  const asked = useRef(0);

  const readTasks = useCallback(async () => {
    const mine = ++asked.current;
    try {
      const rows = await projectsApi.tasks.list(projectId);
      if (mine !== asked.current) return;
      setTasks(Array.isArray(rows) ? rows : []);
      setFailed(false);
    } catch {
      if (mine === asked.current) setFailed(true);
    }
  }, [projectId]);

  useEffect(() => {
    void readTasks();
    let cancelled = false;
    fetch(`/api/projects/${encodeURIComponent(slug)}/files`)
      .then((r) => (r.ok ? r.json() : null))
      .then((rows) => { if (!cancelled && Array.isArray(rows)) setFiles(rows); })
      .catch(() => {});
    return () => { cancelled = true; asked.current += 1; };
  }, [readTasks, slug]);

  useBoardLive(projectId, (e) => { if (e.kind.startsWith("task.")) void readTasks(); });

  return { tasks, failed, files, retry: readTasks };
}
