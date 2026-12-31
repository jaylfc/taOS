import type { EarlierItem } from "./EarlierDetail";

export function isArchiveItem(item: EarlierItem): boolean {
  if (item.outcome === "withdrawn" || item.outcome === "expired") return false;
  if (item.status === "withdrawn" || item.status === "expired") return false;
  return true;
}

export function earlierKey(item: Pick<EarlierItem, "kind" | "id">): string {
  return `${item.kind}:${item.id}`;
}

export function mergeEarlierPage1(existing: EarlierItem[], fresh: EarlierItem[]): EarlierItem[] {
  const freshKeys = new Set(fresh.map(earlierKey));
  const kept = existing.filter((item) => !freshKeys.has(earlierKey(item)));
  return [...fresh, ...kept];
}

export function appendEarlierPage(existing: EarlierItem[], more: EarlierItem[]): EarlierItem[] {
  const seen = new Set(existing.map(earlierKey));
  return [...existing, ...more.filter((item) => !seen.has(earlierKey(item)))];
}

export async function fetchEarlierPage(cursor?: string | null): Promise<{
  items: EarlierItem[];
  nextCursor: string | null;
} | null> {
  const url = cursor
    ? `/api/decisions/earlier?limit=50&cursor=${encodeURIComponent(cursor)}`
    : "/api/decisions/earlier?limit=50";
  const res = await fetch(url, { credentials: "include" });
  if (!res.ok) return null;
  const data = await res.json();
  const raw = Array.isArray(data?.items) ? (data.items as EarlierItem[]) : [];
  return {
    items: raw.filter(isArchiveItem),
    nextCursor: typeof data?.next_cursor === "string" ? data.next_cursor : null,
  };
}
