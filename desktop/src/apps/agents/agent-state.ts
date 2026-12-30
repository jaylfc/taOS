import { type Agent } from "./types";

export type AgentState = "running" | "stopped" | "error" | "deploying" | "paused";

export const STATE_WORD: Record<AgentState, string> = {
  running: "Running",
  stopped: "Stopped",
  error: "Error",
  deploying: "Deploying",
  paused: "Paused",
};

/** The one reading of an agent's state. A stopped container wins over a stale
 *  paused flag (Start clears it); otherwise a frozen container or the flag
 *  reads as paused. */
export function agentState(agent: Agent): AgentState {
  if (agent.status === "stopped") return "stopped";
  if (agent.paused || agent.frozen) return "paused";
  // A deploy that did not finish is stored as "failed".
  if ((agent.status as string) === "failed") return "error";
  return agent.status in STATE_WORD ? (agent.status as AgentState) : "stopped";
}

/** A status word as it is shown: with a capital. */
export const capital = (word: string) => word.charAt(0).toUpperCase() + word.slice(1);

/** A deploy that did not finish leaves no container: nothing to start, stop or read. */
export const neverSetUp = (agent: Agent) => (agent.status as string) === "failed";

export const agentName = (agent: Agent) => agent.display_name || agent.name;
