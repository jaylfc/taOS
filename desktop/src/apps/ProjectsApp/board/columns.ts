import { isWaiting } from "./checkApi";
import type { GroupBy, Task, ViewMode } from "./types";
import type { BoardColumn as MobileBoardColumn } from "../mobile/MobileBoardCarousel";

export const PERSIST_KEY = (pid: string) => `taos.projects.${pid}.board`;
// "timeline" is reserved in the toolbar but not implemented; only persist
// modes that actually render to avoid `lanes!` blowing up on rehydrate.
export const VALID_VIEWS: ViewMode[] = ["lanes", "kanban"];
export const VALID_GROUPS: GroupBy[] = ["assignee", "parent", "label", "priority"];
export const MOBILE_COLUMNS: ReadonlyArray<MobileBoardColumn> = [
  { id: "ready", label: "Ready" },
  { id: "claimed", label: "Claimed" },
  { id: "check", label: "To check" },
  { id: "closed", label: "Closed" },
  { id: "quarantined", label: "Quarantined" },
  { id: "parked", label: "Parked" },
];
export type ColStatus = "ready" | "claimed" | "check" | "closed" | "quarantined" | "parked";

// A waiting card stays "claimed" on the server; on the board it has its own
// column and is not counted under Claimed as well.
export const columnOf = (t: Task): ColStatus =>
  isWaiting(t) ? "check" : t.status === "open" ? "ready" : (t.status as ColStatus);

export const MOVE_LABEL: Partial<Record<ColStatus, string>> = { check: "To check" };
