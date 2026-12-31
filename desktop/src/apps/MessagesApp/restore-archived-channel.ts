interface ArchivedEntry {
  id: string;
  archived_slug?: string;
  original?: { display_name?: string; name?: string };
}

export async function restoreArchivedChannel(
  { channelId, agentId, agents, reload }: {
    channelId: string;
    agentId?: string;
    agents: ArchivedEntry[];
    reload: Array<() => Promise<unknown>>;
  },
): Promise<string | null> {
  if (!agentId) {
    try {
      const res = await fetch(`/api/chat/channels/${encodeURIComponent(channelId)}`, {
        method: "PATCH",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ archived: false }),
      });
      if (!res.ok) {
        const body: { error?: string } = await res.json().catch(() => ({}));
        return body.error ?? `Could not restore chat (${res.status})`;
      }
      for (const read of reload) await read();
      return null;
    } catch (e) {
      return e instanceof Error ? e.message : "Could not restore chat.";
    }
  }
  const entry = agents.find((a) => a.id === agentId);
  if (!entry) return "Agent entry missing: delete only.";
  try {
    const res = await fetch(`/api/agents/archived/${agentId}/restore`, { method: "POST" });
    const body: { error?: string; warning?: string } = await res.json().catch(() => ({}));
    if (!res.ok) return body.error ?? `Could not restore agent (${res.status})`;
    for (const read of reload) await read();
    return body.warning ?? null;
  } catch (e) {
    return e instanceof Error ? e.message : "Could not restore agent.";
  }
}
