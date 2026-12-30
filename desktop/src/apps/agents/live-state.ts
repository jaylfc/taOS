import { type Agent } from "./types";

/** Fetch live container state keyed by agent name. Returns an empty map on any
 *  failure so the list falls back to each agent's stored status. */
export async function fetchLiveContainerStates(): Promise<Record<string, string>> {
  try {
    const res = await fetch("/api/agents/containers");
    if (!res.ok) return {};
    const data = await res.json();
    if (!Array.isArray(data)) return {};
    const out: Record<string, string> = {};
    for (const c of data as Array<Record<string, unknown>>) {
      if (c && typeof c.agent_name === "string" && typeof c.status === "string") {
        out[c.agent_name] = c.status;
      }
    }
    return out;
  } catch {
    return {};
  }
}

/** Overlay an incus container status onto an agent's stored status. */
export function applyLiveState(agent: Agent, live: string | undefined): Agent {
  switch (live) {
    case "Running":
      return { ...agent, status: "running", frozen: false };
    case "Frozen":
      return { ...agent, status: "running", frozen: true };
    case "Stopped":
      return { ...agent, status: "stopped", frozen: false };
    case "Error":
      return { ...agent, status: "error", frozen: false };
    default:
      return agent;
  }
}
