import type { Notification } from "@/stores/notification-store";

export const SEARCH_DEBOUNCE_MS = 250;
export const PAGE_SIZE = 50;

export const LEVEL_COLORS: Record<Notification["level"], string> = {
  info: "text-shell-text-secondary",
  success: "text-shell-ok",
  warning: "text-warning-text",
  error: "text-shell-danger",
};

export const LEVELS = Object.keys(LEVEL_COLORS) as Notification["level"][];

export type RangeKey = "today" | "7d" | "30d" | "all" | "custom";
export type StateKey = "all" | "unread" | "archived";

export const RANGES: { key: RangeKey; label: string }[] = [
  { key: "today", label: "Today" },
  { key: "7d", label: "7 days" },
  { key: "30d", label: "30 days" },
  { key: "all", label: "All" },
  { key: "custom", label: "Custom" },
];

export const STATES: { key: StateKey; label: string }[] = [
  { key: "all", label: "All" },
  { key: "unread", label: "Unread" },
  { key: "archived", label: "Archived" },
];

export function formatTime(ts: number): string {
  const delta = Date.now() - ts;
  if (delta < 60_000) return "just now";
  if (delta < 3600_000) return `${Math.floor(delta / 60_000)}m ago`;
  if (delta < 86400_000) return `${Math.floor(delta / 3600_000)}h ago`;
  return `${Math.floor(delta / 86400_000)}d ago`;
}

const SOURCE_NAMES = new Map([
  ["auth_requests", "Access request"],
  ["agent_scope_requests", "Access request"],
  ["auth_broker", "Sign-in"],
]);

/** The source in words: "disk_quota" is "Disk quota". */
export function sourceName(source: string): string {
  const known = SOURCE_NAMES.get(source);
  if (known) return known;
  if (source.startsWith("mirror:")) return "Another controller";
  const words = source.replace(/[._]+/g, " ").trim();
  return words.charAt(0).toUpperCase() + words.slice(1);
}

export function dayLabel(ts: number): string {
  const d = new Date(ts);
  const now = new Date();
  const start = (x: Date) => new Date(x.getFullYear(), x.getMonth(), x.getDate()).getTime();
  const diff = Math.round((start(now) - start(d)) / 86400000);
  if (diff === 0) return "Today";
  if (diff === 1) return "Yesterday";
  return d.toLocaleDateString(undefined, { day: "numeric", month: "long", year: "numeric" });
}

function dayStartSeconds(value: string): number | undefined {
  if (!value) return undefined;
  const [y, m, d] = value.split("-").map(Number);
  if (!y || !m || !d) return undefined;
  return Math.floor(new Date(y, m - 1, d).getTime() / 1000);
}

export function rangeBounds(
  range: RangeKey,
  customFrom: string,
  customTo: string,
): { since?: number; until?: number } {
  const nowSec = Math.floor(Date.now() / 1000);
  switch (range) {
    case "today": {
      const start = new Date();
      start.setHours(0, 0, 0, 0);
      return { since: Math.floor(start.getTime() / 1000) };
    }
    case "7d":
      return { since: nowSec - 7 * 86400 };
    case "30d":
      return { since: nowSec - 30 * 86400 };
    case "custom": {
      const since = dayStartSeconds(customFrom);
      let until: number | undefined;
      if (customTo) {
        const [y, m, d] = customTo.split("-").map(Number);
        if (y && m && d) {
          until = Math.floor(new Date(y, m - 1, d + 1).getTime() / 1000) - 1;
        }
      }
      return { since, until };
    }
    default:
      return {};
  }
}

export function toggle<T>(list: T[], value: T): T[] {
  return list.includes(value) ? list.filter((v) => v !== value) : [...list, value];
}
