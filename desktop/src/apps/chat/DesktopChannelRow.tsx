import { Bot, Globe, Hash, MoreHorizontal, Users } from "lucide-react";
import type { MenuItem } from "@/components/ContextMenu";
import { useMenu } from "@/components/look";
import { MessageAvatar } from "./MessageAvatar";
import type { AgentPresence, Channel } from "./types";

/**
* Small status dot shown next to agent DM channel names in the sidebar.
* - working: amber with a pulse animation (agent is actively generating).
* - live:   emerald solid (agent is running and available).
* - idle:   muted gray (agent is paused, stopped, or otherwise unavailable).
*/
export function PresenceDot({ presence }: { presence: AgentPresence }) {
  const is = (presence === "live") ? (
    <span
      className="relative inline-flex h-1.5 w-1.5 shrink-0 rounded-full bg-emerald-400"
      role="img"
      aria-label="Agent is live"
    />
  ) : presence === "working" ? (
    <span
      className="relative inline-flex h-1.5 w-1.5 shrink-0"
      role="img"
      aria-label="Agent is working"
    >
      <span className="taos-status-pulse absolute inset-0 rounded-full bg-amber-400" />
      <span className="relative inline-flex h-1.5 w-1.5 rounded-full bg-amber-400" />
    </span>
  ) : (
    <span
      className="relative inline-flex h-1.5 w-1.5 shrink-0 rounded-full bg-shell-text-tertiary"
      role="img"
      aria-label="Agent is idle"
    />
  );
  return is;
}

/** One chat in the list at the side, with its menu. */
export function DesktopChannelRow({
  channel: ch, isA2A, agentMember, selected, count, mentionCount, presence, onSelect, menuItems,
}: {
  channel: Channel; isA2A: boolean; agentMember?: string; selected: boolean; count: number; mentionCount: number;
  presence?: AgentPresence; onSelect: (id: string) => void; menuItems?: (channel: Channel) => MenuItem[];
}) {
  const menu = useMenu(() => menuItems?.(ch) ?? []);
  const hasMenu = Boolean(menuItems);
  return (
    <div className="group flex items-center gap-1 rounded-[10px] transition-colors" {...menu.bind}>
      <button
        type="button"
        onClick={() => onSelect(ch.id)}
        aria-pressed={selected}
        className={`min-w-0 flex-1 flex items-center gap-2.5 px-2.5 py-2 text-left rounded-[10px] ${
          selected ? "bg-shell-surface-active border-l-2 border-accent-line" : "hover:bg-shell-surface-hover"
        }`}
        aria-label={`Channel ${ch.name}`}
        title={isA2A ? "Agent coordination — mention @<slug> to hand off." : undefined}
      >
        {agentMember ? (
          <MessageAvatar size={30} authorId={agentMember} displayName={agentMember} kind="agent" />
        ) : isA2A ? (
          <span className="shrink-0 grid place-items-center w-[30px] h-[30px] rounded-[9px] bg-accent-soft border border-accent-line text-accent-strong">
            <Bot size={15} aria-hidden />
          </span>
        ) : (
          <span className="shrink-0 grid place-items-center w-[30px] h-[30px] rounded-[9px] bg-shell-surface-active text-shell-text-secondary">
            {ch.type === "group" ? <Users size={15} aria-hidden /> : ch.type === "dm-remote" ? <Globe size={15} data-lucide="globe" aria-hidden /> : <Hash size={15} aria-hidden />}
          </span>
        )}
        <span className={`truncate flex-1 text-[14px] tracking-tight ${count > 0 ? "font-bold text-shell-text" : "font-semibold text-shell-text"}`}>{ch.name}</span>
        {presence ? <PresenceDot presence={presence} /> : null}
        {mentionCount > 0 && (
          <span className="shrink-0 bg-mention text-white text-[10px] font-bold rounded-full min-w-[18px] h-[18px] flex items-center justify-center px-1 tabular-nums" aria-label={`${mentionCount} ${mentionCount === 1 ? "mention" : "mentions"}`}>@{mentionCount}</span>
        )}
        {count > 0 && (
          <span className="shrink-0 bg-unread text-white text-[10px] font-bold rounded-full min-w-[18px] h-[18px] flex items-center justify-center px-1 tabular-nums">{count}</span>
        )}
      </button>
      {hasMenu && (
        <button
          type="button"
          aria-label={`More actions for ${ch.name}`}
          className="shrink-0 mr-1 w-11 h-11 min-w-[44px] min-h-[44px] grid place-items-center rounded-lg text-shell-text-tertiary opacity-100 [@media(hover:hover)]:opacity-0 [@media(hover:hover)]:group-hover:opacity-100 [@media(hover:hover)]:group-focus-within:opacity-100 focus:opacity-100 hover:text-shell-text hover:bg-shell-surface-hover"
          aria-haspopup="menu"
          onClick={(e) => menu.openFrom(e.currentTarget)}
        >
          <MoreHorizontal size={16} aria-hidden />
        </button>
      )}
      {menu.node}
    </div>
  );
}
