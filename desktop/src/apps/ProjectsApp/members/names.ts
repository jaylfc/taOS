export interface AgentSummary {
  id: string;
  name: string;
  display_name?: string;
  emoji?: string;
  color?: string;
}

export interface ExternalAgentSummary {
  handle: string;
  canonical_id?: string;
  display_name?: string;
  framework?: string;
}

// Friendly label for the agent-type pill (the framework an agent connects with).
export function frameworkLabel(fw?: string): string {
  if (!fw) return "";
  const map: Record<string, string> = {
    "claude-code": "Claude Code",
    kilo: "Kilo",
    opencode: "opencode",
    hermes: "Hermes",
    "grok-build": "Grok",
    grok: "Grok",
  };
  return map[fw] || fw;
}

export function formatMemberLabel(memberId: string, byId: Map<string, AgentSummary>): {
  label: string;
  emoji?: string;
  hint?: string;
} {
  const agent = byId.get(memberId);
  if (agent) {
    return {
      label: agent.display_name || agent.name,
      emoji: agent.emoji,
      hint: agent.name !== (agent.display_name || agent.name) ? agent.name : undefined,
    };
  }
  return { label: memberId };
}

export function formatExternalMemberLabel(
  memberId: string,
  byHandle: Map<string, ExternalAgentSummary>,
): {
  label: string;
  hint?: string;
} {
  const entry = byHandle.get(memberId);
  if (entry) {
    const label = entry.display_name || entry.handle || memberId;
    const hint =
      entry.display_name && entry.handle && entry.display_name !== entry.handle
        ? entry.handle
        : undefined;
    return { label, hint };
  }
  return { label: memberId };
}
