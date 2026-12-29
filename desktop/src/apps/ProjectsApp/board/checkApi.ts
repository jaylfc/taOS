import { withCsrf } from "@/lib/csrf";

async function post(pid: string, tid: string, step: "to-check" | "send-back", body?: object): Promise<void> {
  const r = await fetch(`/api/projects/${pid}/tasks/${tid}/${step}`, withCsrf({
    method: "POST",
    credentials: "include",
    headers: { "Content-Type": "application/json" },
    body: body ? JSON.stringify(body) : undefined,
  }));
  if (!r.ok) throw new Error(`${r.status}: ${await r.text().catch(() => r.statusText)}`);
}

/** The two steps between "claimed" and "closed": to be looked at, and back. */
export const checkApi = {
  mark: (pid: string, tid: string) => post(pid, tid, "to-check"),
  sendBack: (pid: string, tid: string, comment?: string) =>
    post(pid, tid, "send-back", comment ? { comment } : undefined),
};

export function isWaiting(task: { status: string; to_check_at?: number | null }): boolean {
  return task.status === "claimed" && !!task.to_check_at;
}
