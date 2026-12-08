export interface UnreadTickFrame {
  type: "unread_tick";
  channel_id: string;
  mention: boolean;
}

export interface UnreadState {
  unread: Record<string, number>;
  mentions: Record<string, number>;
}

/**
 * Fold a background `unread_tick` frame into the sidebar badge state. The tick
 * means "something newer than what you have read" in *channel_id*: bump that
 * channel's unread count, and bump its mention count when the frame says the new
 * message @-mentions the current user. Returns fresh maps (never mutates the
 * inputs) so React state updates stay pure. A tick with no channel id is ignored.
 */
export function applyUnreadTick(
  unread: Record<string, number>,
  tick: UnreadTickFrame,
  mentions: Record<string, number> = {},
): UnreadState {
  const channelId = tick.channel_id;
  if (!channelId) return { unread: { ...unread }, mentions: { ...mentions } };
  const nextUnread = { ...unread, [channelId]: (unread[channelId] ?? 0) + 1 };
  const nextMentions = tick.mention
    ? { ...mentions, [channelId]: (mentions[channelId] ?? 0) + 1 }
    : { ...mentions };
  return { unread: nextUnread, mentions: nextMentions };
}

/**
 * Target channel for Alt+ArrowUp / Alt+ArrowDown sidebar navigation: the next
 * or previous id in *ordered* (the sidebar's flattened channel order), wrapping
 * at either end. Returns null when the selection is not in the order or the
 * order has fewer than two channels (nothing to move between).
 */
export function channelNavTarget(
  ordered: string[],
  selected: string | null,
  direction: "up" | "down",
): string | null {
  if (!selected || ordered.length < 2) return null;
  const idx = ordered.indexOf(selected);
  if (idx === -1) return null;
  const delta = direction === "down" ? 1 : -1;
  return ordered[(idx + delta + ordered.length) % ordered.length] ?? null;
}