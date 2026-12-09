import { withCsrf } from "@/lib/csrf";

export type ProjectTaskEvent = {
  id: string;
  task_id: string;
  project_id: string;
  // Denormalised context (tsk-jn37rt AMENDMENT): resolved at event time and
  // returned by both /history and /api/history/search, so the wire shape is
  // identical here.  Nullable: rows written before the amendment carry NULL.
  project_name: string | null;
  project_slug: string | null;
  element_id: string | null;
  task_title: string | null;
  actor_id: string;
  actor_kind: "agent" | "human";
  actor_handle: string | null;
  action: string;
  field: string | null;
  before: unknown;
  after: unknown;
  context: Record<string, unknown> | null;
  ts: number;
};

async function http<T>(path: string, init?: RequestInit): Promise<T> {
  // withCsrf attaches X-CSRF-Token on mutating methods (POST/PUT/PATCH/DELETE);
  // without it, cookie-authenticated project create/update/delete 403 with
  // "CSRF token missing". Non-mutating GETs pass through unchanged.
  const headers = new Headers(init?.headers);
  headers.set("Content-Type", "application/json");
  const r = await fetch(path, withCsrf({
    credentials: "include",
    ...init,
    headers,
  }));
  if (!r.ok) {
    const text = await r.text().catch(() => r.statusText);
    throw new Error(`${r.status}: ${text}`);
  }
  return (await r.json()) as T;
}

export const projectsHistoryApi = {
  listHistory: (pid: string, tid: string) =>
    http<{ items: ProjectTaskEvent[] }>(`/api/projects/${pid}/tasks/${tid}/history`).then((r) => r.items),
  revertEvent: (pid: string, tid: string, eventId: string) =>
    http<ProjectTaskEvent>(`/api/projects/${pid}/tasks/${tid}/revert`, {
      method: "POST",
      body: JSON.stringify({ event_id: eventId }),
    }),
};
