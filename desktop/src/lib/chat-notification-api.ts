async function _ensureOk(r: Response): Promise<void> {
  if (r.ok) return;
  let body: { error?: string } | null = null;
  try { body = await r.json(); } catch { /* ignore */ }
  throw new Error(body?.error || `HTTP ${r.status}`);
}

/** The three per-user notification levels the backend accepts (taOStalk P1a). */
export const NOTIFICATION_LEVELS = ["all", "mentions", "muted"] as const;
export type NotificationLevel = (typeof NOTIFICATION_LEVELS)[number];

export async function getNotificationLevel(channelId: string): Promise<NotificationLevel> {
  const r = await fetch(`/api/chat/channels/${channelId}/notification-level`);
  await _ensureOk(r);
  const body = await r.json();
  return (body.level ?? "all") as NotificationLevel;
}

export async function setNotificationLevel(
  channelId: string,
  level: NotificationLevel,
): Promise<NotificationLevel> {
  const r = await fetch(`/api/chat/channels/${channelId}/notification-level`, {
    method: "PUT",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ level }),
  });
  await _ensureOk(r);
  const body = await r.json();
  return (body.level ?? level) as NotificationLevel;
}