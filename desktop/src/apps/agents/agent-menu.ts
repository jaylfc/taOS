import type { MenuItem } from "@/components/ContextMenu";
import { type Agent } from "./types";
import { agentState, neverSetUp } from "./agent-state";
import type { DetailTab } from "./AgentDetailPanel";

export interface AgentActions {
  open: (name: string, tab?: DetailTab) => void;
  run: (name: string, action: "start" | "pause" | "resume") => void;
  ask: (name: string, action: "stop" | "restart") => void;
  remove: (name: string) => void;
}

/** Everything that can be done with one agent: the right-click, long-press and
 *  "More" menus all show this list. */
export function agentMenu(agent: Agent, on: AgentActions, busy: boolean): MenuItem[] {
  const state = agentState(agent);
  const live = state !== "stopped" && state !== "paused" && agent.status === "running";
  const running = agent.status === "running";
  const n = agent.name;
  const broken = state === "error" && !neverSetUp(agent);
  const items: MenuItem[] = [{ label: "Open", action: () => on.open(n) }];
  const life = (label: string, action: () => void) => items.push({ label, action, disabled: busy });
  if (state === "stopped") life("Start", () => on.run(n, "start"));
  if (state === "paused") life("Resume", () => on.run(n, "resume"));
  if (broken) {
    life("Start", () => on.run(n, "start"));
    life("Restart", () => on.ask(n, "restart"));
    life("Stop", () => on.ask(n, "stop"));
  }
  if (live) {
    life("Pause", () => on.run(n, "pause"));
    life("Restart", () => on.ask(n, "restart"));
    life("Stop", () => on.ask(n, "stop"));
  }
  if (running || broken) items.push({ label: "View logs", action: () => on.open(n, "logs") });
  if (running) {
    items.push({ label: "Manage skills", action: () => on.open(n, "skills") });
    items.push({ label: "Messages", action: () => on.open(n, "messages") });
  }
  items.push({ label: "Archive", action: () => on.remove(n) });
  return items;
}
