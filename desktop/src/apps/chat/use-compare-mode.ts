import { useCallback, useState } from "react";

import { listAgents } from "@/lib/browser-agent-api";
import { fanOutPrompt, type AgentOption, type ComparePane, type PaneSender } from "@/lib/compare";

/**
 * Split-view comparison state for the Messages app (taOS #137, tsk-rjy7r4).
 *
 * Extracted into its own hook so the baselined MessagesApp orchestrator only
 * mounts CompareView and toggles the mode, instead of carrying the pane list,
 * the fan-out sender, and the agent lookup inline. Client-side fan-out only:
 * no server fan-out endpoint, no session persistence.
 */

/** One pane's send: post the shared prompt to the pane's bound agent channel. */
export function makeCompareSender(): PaneSender {
  return async (paneId, prompt, pane) => {
    const t0 = Date.now();
    const r = await fetch("/api/chat/messages", {
      method: "POST", credentials: "include",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({
        channel_id: paneId, author_id: "user", author_type: "user",
        content: prompt, content_type: "text", agent: pane.agent,
      }),
    });
    if (!r.ok) throw new Error(`HTTP ${r.status}`);
    const data = await r.json().catch(() => ({}));
    return {
      content: data.content ?? prompt,
      tokens: data.tokens ?? 0,
      latencyMs: Date.now() - t0,
    };
  };
}

export interface CompareMode {
  active: boolean;
  panes: ComparePane[];
  agents: AgentOption[];
  send: PaneSender;
  toggle: () => void;
  setPanes: (panes: ComparePane[]) => void;
  fanOut: typeof fanOutPrompt;
}

/** Compare-mode state + the agent-backed pane list, lazily loaded on first open. */
export function useCompareMode(): CompareMode {
  const [active, setActive] = useState(false);
  const [panes, setPanes] = useState<ComparePane[]>([]);
  const [agents, setAgents] = useState<AgentOption[]>([]);
  const send = makeCompareSender();

  const toggle = useCallback(() => {
    const opening = !active;
    setActive(opening);
    // Lazy-load the agent list on first open. The fetch is kicked off OUTSIDE
    // the setActive updater: side effects inside a state-updater function are
    // unsafe (React may call it during render or double-invoke it), which is
    // what dropped the pane seeding before.
    if (opening && agents.length === 0) {
      listAgents().then((list) => {
        const mapped = list.map((a) => ({ id: a.id, name: a.name }));
        setAgents(mapped);
        // Seed the pane list from the first two agents on first open.
        setPanes((prev) => (prev.length === 0 ? mapped.slice(0, 2).map((a) => ({ id: a.id, agent: a.name })) : prev));
      });
    }
  }, [active, agents.length]);

  return { active, panes, agents, send, toggle, setPanes, fanOut: fanOutPrompt };
}