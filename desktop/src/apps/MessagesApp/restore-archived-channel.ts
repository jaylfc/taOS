interface ArchivedEntry {
  id: string;
  archived_slug?: string;
  original?: { display_name?: string; name?: string };
}

/** Restores the agent behind an archived chat, then reads the lists again. */
export async function restoreArchivedChannel(
  channelName: string,
  { agentId, agents, reload }: { agentId?: string; agents: ArchivedEntry[]; reload: Array<() => Promise<unknown>> },
): Promise<void> {
  if (!agentId) return window.alert(`Cannot restore channel "${channelName}": no associated agent found.`);
  const entry = agents.find((a) => a.id === agentId);
  if (!entry) return window.alert("Agent entry missing: delete only.");
  if (!window.confirm(`Restore agent "${entry.original?.display_name || entry.original?.name || entry.archived_slug}"?`)) return;
  try {
    const res = await fetch(`/api/agents/archived/${agentId}/restore`, { method: "POST" });
    const body: { error?: string; warning?: string } = await res.json().catch(() => ({}));
    if (!res.ok) return window.alert(`Restore failed: ${body.error ?? res.status}`);
    for (const read of reload) await read();
    // Restored, but the server has something the person should know.
    if (body.warning) window.alert(body.warning);
  } catch (e) {
    window.alert(`Network error: ${String(e)}`);
  }
}
