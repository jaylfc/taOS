import { useCallback, useEffect, useState } from "react";
import { useAgentShortcuts } from "@/hooks/use-agent-shortcuts";
import { fetchDesktopStatus, type DesktopStatus } from "../agent-actions";
import {
  fetchConversations,
  createConversation,
  type AgentConversation,
} from "../chat/agent-sessions";

/**
 * Agent DM session state for the Messages app (moved out of index.tsx to keep
 * that file under the size ratchet; moved-code only, behaviour unchanged).
 *
 * Owns everything the agent header/actions strip and the session controls need:
 * the DM agent slug derived from the current channel, the agent shortcut list,
 * the desktop status, the conversation list, and the new-conversation handler.
 * The caller keeps ``selectedChannelRef`` (shared with the WebSocket path) and
 * passes it in so conversation creation can detect mid-flight navigation.
 */
export function useAgentSession({
  currentChannel,
  selectedChannel,
  lastMessageId,
  projectId,
  fetchChannels,
  handleSelectChannel,
  selectedChannelRef,
}: {
  currentChannel: { type?: string; members?: string[] } | undefined;
  selectedChannel: string | null;
  lastMessageId: string | null;
  projectId: string | undefined;
  fetchChannels: () => Promise<unknown>;
  handleSelectChannel: (channelId: string) => void;
  selectedChannelRef: React.MutableRefObject<string | null>;
}) {
  /* ---- agent conversation sessions (#2123) ---- */
  const dmAgentSlug =
    currentChannel?.type === "dm"
      ? (currentChannel.members ?? []).find((m) => m !== "user")
      : undefined;

  const [agentConversations, setAgentConversations] = useState<AgentConversation[]>([]);
  const [creatingConversation, setCreatingConversation] = useState(false);

  /* ---- agent actions (Open terminal / Open desktop) ---- */
  const { shortcuts: agentShortcuts } = useAgentShortcuts(dmAgentSlug ?? "");
  const [desktopStatus, setDesktopStatus] = useState<DesktopStatus | null>(null);
  useEffect(() => {
    if (!dmAgentSlug) {
      setDesktopStatus(null);
      return;
    }
    let cancelled = false;
    void fetchDesktopStatus(dmAgentSlug).then((status) => {
      if (!cancelled) setDesktopStatus(status);
    });
    return () => { cancelled = true; };
  }, [dmAgentSlug]);

  useEffect(() => {
    if (!dmAgentSlug) {
      setAgentConversations([]);
      return;
    }
    let cancelled = false;
    fetchConversations(dmAgentSlug)
      .then((list: AgentConversation[]) => { if (!cancelled) setAgentConversations(list); })
      .catch(() => { if (!cancelled) setAgentConversations([]); });
    return () => { cancelled = true; };
  }, [dmAgentSlug, selectedChannel, lastMessageId]);

  const handleNewConversation = useCallback(async () => {
    if (!dmAgentSlug || creatingConversation) return;
    const originChannel = selectedChannelRef.current;
    setCreatingConversation(true);
    try {
      const conv = await createConversation(dmAgentSlug, projectId);
      await fetchChannels();
      // If the user navigated away while creation was in flight, the
      // new session simply exists in the list -- do not select it over
      // the channel the user chose in the meantime.
      if (selectedChannelRef.current !== originChannel) return;
      setAgentConversations(
        await fetchConversations(dmAgentSlug).catch(() => [] as AgentConversation[]),
      );
      handleSelectChannel(conv.id);
    } catch {
      /* ignore -- the selector stays on the current conversation */
    } finally {
      setCreatingConversation(false);
    }
  }, [dmAgentSlug, creatingConversation, fetchChannels, handleSelectChannel, projectId]);

  return {
    dmAgentSlug,
    agentShortcuts,
    desktopStatus,
    agentConversations,
    creatingConversation,
    handleNewConversation,
  };
}