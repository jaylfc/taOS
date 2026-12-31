const KEY = "__taosOpenAgentSlug";
const EVENT = "taos:open-agent";

export type AgentDetailTab = "overview" | "logs" | "traces" | "persona" | "memory" | "framework" | "permissions" | "skills" | "messages" | "shortcuts";
export type AgentHandoff = { slug: string; tab?: AgentDetailTab };

type HandoffWindow = Window & { [KEY]?: AgentHandoff };

export function requestOpenAgent(slug: string, tab: AgentDetailTab = "overview"): void {
  const detail: AgentHandoff = { slug, tab };
  (window as HandoffWindow)[KEY] = detail;
  window.dispatchEvent(new CustomEvent(EVENT, { detail }));
}

export function peekOpenAgent(): AgentHandoff | null {
  const v = (window as HandoffWindow)[KEY];
  return v && typeof v.slug === "string" && v.slug ? v : null;
}

export function takeOpenAgent(): AgentHandoff | null {
  const v = peekOpenAgent();
  if (v) (window as HandoffWindow)[KEY] = undefined;
  return v;
}

export function subscribeOpenAgent(onOpen: (detail: AgentHandoff) => void): () => void {
  const handler = (e: Event) => {
    const raw = (e as CustomEvent<AgentHandoff>).detail;
    const slug = raw && typeof raw.slug === "string" ? raw.slug : "";
    if (!slug) return;
    const pending = takeOpenAgent();
    if (pending) onOpen(pending);
  };
  window.addEventListener(EVENT, handler);
  return () => window.removeEventListener(EVENT, handler);
}
