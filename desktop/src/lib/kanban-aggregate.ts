// The cross-project aggregate read for the Kanban Viewer (S1, #2639). Kept out of
// `projects.ts` so that file's line-count ratchet baseline is untouched: the
// aggregate is a plain GET, so it needs no CSRF token and no shared `http` helper.
// The Kanban Viewer S2 live layer re-reads one project's slice here when a
// `projects.task.changed` frame lands for it.

import type { ProjectTask } from "./projects";

export type ProjectTaskAggregateItem = {
  project_id: string;
  name: string | null;
  slug: string | null;
  tasks: ProjectTask[];
};

export type ProjectTaskAggregate = {
  items: ProjectTaskAggregateItem[];
};

export async function fetchTaskAggregate(
  status?: string,
): Promise<ProjectTaskAggregate> {
  const url = `/api/projects/tasks/aggregate${status ? `?status=${status}` : ""}`;
  const r = await fetch(url, { credentials: "include" });
  if (!r.ok) {
    const text = await r.text().catch(() => r.statusText);
    throw new Error(`${r.status}: ${text}`);
  }
  return (await r.json()) as ProjectTaskAggregate;
}

export async function fetchProjectTasks(
  projectId: string,
): Promise<ProjectTask[]> {
  const r = await fetch(`/api/projects/${projectId}/tasks`, {
    credentials: "include",
  });
  if (!r.ok) {
    const text = await r.text().catch(() => r.statusText);
    throw new Error(`${r.status}: ${text}`);
  }
  const body = (await r.json()) as { items: ProjectTask[] };
  return body.items;
}