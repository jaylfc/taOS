export interface SshHost {
  host: string;
  port: number;
  username: string;
}

export interface ShortcutProp {
  wsUrl: string;
  ticket: string;
}

/** What a terminal is connected to. */
export type Target =
  | { mode: "local" }
  | ({ mode: "ssh"; password: string } & SshHost)
  | ({ mode: "shortcut" } & ShortcutProp);

const RECENT_KEY = "tinyagentos.terminal.recentSsh";
const KEEP = 8;

export const hostLabel = (h: SshHost) => `${h.username}@${h.host}:${h.port}`;

export function loadRecent(): SshHost[] {
  try {
    const kept: unknown = JSON.parse(localStorage.getItem(RECENT_KEY) ?? "[]");
    return Array.isArray(kept) ? (kept as SshHost[]).slice(0, KEEP) : [];
  } catch {
    return [];
  }
}

const others = (entry: SshHost) => loadRecent().filter((h) => hostLabel(h) !== hostLabel(entry));

function keep(hosts: SshHost[]): SshHost[] {
  try {
    localStorage.setItem(RECENT_KEY, JSON.stringify(hosts.slice(0, KEEP)));
  } catch {
    // no room or not allowed: the list is only a convenience
  }
  return loadRecent();
}

export const saveRecent = (entry: SshHost) => keep([entry, ...others(entry)]);
export const removeRecent = (entry: SshHost) => keep(others(entry));
