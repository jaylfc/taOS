export type Tab = "workspace" | "board" | "canvas" | "tasks" | "files" | "messages" | "members" | "activity" | "decisions" | "routines" | "community" | "lists";
export const TABS: Tab[] = ["workspace", "board", "canvas", "tasks", "files", "messages", "members", "activity", "decisions", "routines", "community", "lists"];

export function isTab(value: string | undefined): value is Tab {
  return value != null && (TABS as string[]).includes(value);
}

// The directory a deep-linked file lives in, used to open the Files tab in the
// right folder. "docs/plan.md" -> "docs"; a root-level file -> "".
export function dirOf(path: string): string {
  const i = path.lastIndexOf("/");
  return i === -1 ? "" : path.slice(0, i);
}

export interface AgentSummary {
  id: string;
  name: string;
  display_name?: string;
}

export function readTaskParam(): string | null {
  if (typeof window === "undefined") return null;
  return new URLSearchParams(window.location.search).get("task");
}

export function setTaskParam(taskId: string | null) {
  if (typeof window === "undefined") return;
  const url = new URL(window.location.href);
  if (taskId) url.searchParams.set("task", taskId);
  else url.searchParams.delete("task");
  window.history.pushState({}, "", url);
}

// The drilled-in element id rides the URL next to `task` so deep links and
// open-in-new-window work per element (per design doc slice 3).
export function readElementParam(): string | null {
  if (typeof window === "undefined") return null;
  return new URLSearchParams(window.location.search).get("element");
}

export function setElementParam(elementId: string | null) {
  if (typeof window === "undefined") return;
  const url = new URL(window.location.href);
  if (elementId) url.searchParams.set("element", elementId);
  else url.searchParams.delete("element");
  window.history.pushState({}, "", url);
}
