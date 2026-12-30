import type { MenuItem } from "@/components/ContextMenu";
import type { Channel } from "./types";

export interface ChatMenuActions {
  open: () => void;
  mute?: () => void;   // the person's own notifications, never the agent
  unmute?: () => void;
  agentInfo?: () => void;
  agentSettings?: () => void;
  channelSettings?: () => void;
  archiveChat?: () => void;
  message?: () => void;
}

export function canManageChannel(channel: Pick<Channel, "type" | "project_id" | "settings"> | undefined): boolean {
  if (!channel) return false;
  if (channel.type === "dm-remote") return false;
  if (channel.settings?.kind === "a2a") return false;
  if (channel.project_id) return false;
  return true;
}

export function chatMenu(
  actions: ChatMenuActions,
  opts: { muted?: boolean; canArchive?: boolean; isAgentDm?: boolean },
): MenuItem[] {
  const items: MenuItem[] = [{ id: "open", label: "Open", action: actions.open }];
  if (actions.mute || actions.unmute) {
    items.push({
      id: "mute",
      label: opts.muted ? "Unmute" : "Mute",
      action: opts.muted ? actions.unmute : actions.mute,
    });
  }
  if (actions.agentInfo) {
    items.push({ id: "agent-info", label: "Agent info", action: actions.agentInfo });
  }
  if (actions.agentSettings) {
    items.push({ id: "agent-settings", label: "Agent settings", action: actions.agentSettings });
  }
  if (actions.channelSettings) {
    items.push({ id: "channel-settings", label: "Channel settings", action: actions.channelSettings });
  }
  if (opts.canArchive && actions.archiveChat) {
    items.push({ id: "sep-archive", label: "", separator: true });
    items.push({ id: "archive-chat", label: "Delete chat", action: actions.archiveChat, danger: true });
  }
  return items;
}

export function guestMenu(actions: { message?: () => void; agentInfo?: () => void }): MenuItem[] {
  const items: MenuItem[] = [];
  if (actions.message) items.push({ id: "message", label: "Message", action: actions.message });
  if (actions.agentInfo) items.push({ id: "agent-info", label: "Agent info", action: actions.agentInfo });
  return items;
}
