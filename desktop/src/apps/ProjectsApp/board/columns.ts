import { isWaiting } from "./checkApi";
import type { GroupBy, Task, ViewMode } from "./types";

export const PERSIST_KEY = (pid: string) => `taos.projects.${pid}.board`;
// "timeline" is reserved in the toolbar but not implemented; only persist
// modes that actually render to avoid `lanes!` blowing up on rehydrate.
export const VALID_VIEWS: ViewMode[] = ["lanes", "kanban"];
export const VALID_GROUPS: GroupBy[] = ["assignee", "parent", "label", "priority"];
export type ColStatus = "ready" | "claimed" | "check" | "closed" | "quarantined" | "parked";

// A waiting card stays "claimed" on the server; on the board it has its own
// column and is not counted under Claimed as well.
export const columnOf = (t: Task): ColStatus =>
  isWaiting(t) ? "check" : t.status === "open" ? "ready" : (t.status as ColStatus);

export const COLUMN_NAME: Record<ColStatus, string> = {
  ready: "Ready", claimed: "Being worked on", check: "To check",
  closed: "Done", quarantined: "Quarantined", parked: "Parked",
};
export const MOVE_TARGETS = ["ready", "claimed", "check", "closed"] as const;
/** The four that always show; the other two only when they hold a card. */
export const shownColumns = (count: (s: ColStatus) => number): ColStatus[] =>
  (["ready", "claimed", "check", "closed", "quarantined", "parked"] as ColStatus[])
    .filter((s) => (s !== "quarantined" && s !== "parked") || count(s) > 0);
