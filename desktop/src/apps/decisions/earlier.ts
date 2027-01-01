import type { EarlierItem } from "./EarlierDetail";

export const EARLIER_PAGE_SIZE = 50;

export function isArchiveItem(item: EarlierItem): boolean {
  if (item.outcome === "withdrawn" || item.outcome === "expired") return false;
  if (item.status === "withdrawn" || item.status === "expired") return false;
  return true;
}

export function earlierKey(item: Pick<EarlierItem, "kind" | "id">): string {
  return `${item.kind}:${item.id}`;
}

function isStrictlyOlder(a: EarlierItem, b: EarlierItem): boolean {
  const ta = Number(a.decided_at ?? 0);
  const tb = Number(b.decided_at ?? 0);
  if (ta !== tb) return ta < tb;
  if (a.kind !== b.kind) return a.kind > b.kind;
  return a.id > b.id;
}

/**
 * Merge a fresh page 1 into already-loaded Archive pages on a silent refresh:
 * - If the fresh page is the complete list (`!hasMore` or fewer than `pageSize`
 *   rows), nothing older can exist: replace outright so withdrawn tail rows go.
 * - Rows within fresh page 1's time range that are no longer in `fresh` are dropped.
 * - Only existing rows strictly older than the last row of `fresh` stay.
 * - If a full page of brand-new rows arrived with no overlap against `existing`,
 *   there is a gap between page 1 and the old rows: replace instead of merging.
 */
export function mergeEarlierPage1(
  existing: EarlierItem[],
  fresh: EarlierItem[],
  opts?: { pageSize?: number; hasMore?: boolean },
): { items: EarlierItem[]; replaced: boolean } {
  const pageSize = opts?.pageSize ?? EARLIER_PAGE_SIZE;
  const hasMore = opts?.hasMore ?? fresh.length >= pageSize;
  const oldestFresh = fresh[fresh.length - 1];
  if (!oldestFresh || existing.length === 0 || !hasMore) {
    return { items: fresh, replaced: true };
  }

  const existingKeys = new Set(existing.map(earlierKey));
  const hasOverlap = fresh.some((item) => existingKeys.has(earlierKey(item)));
  if (!hasOverlap) {
    return { items: fresh, replaced: true };
  }

  const freshKeys = new Set(fresh.map(earlierKey));
  const olderTail = existing.filter(
    (item) => !freshKeys.has(earlierKey(item)) && isStrictlyOlder(item, oldestFresh),
  );
  return { items: [...fresh, ...olderTail], replaced: false };
}

export function appendEarlierPage(existing: EarlierItem[], more: EarlierItem[]): EarlierItem[] {
  const seen = new Set(existing.map(earlierKey));
  return [...existing, ...more.filter((item) => !seen.has(earlierKey(item)))];
}

export async function fetchEarlierPage(opts?: {
  cursor?: string | null;
  q?: string;
}): Promise<{
  items: EarlierItem[];
  nextCursor: string | null;
  hasMore: boolean;
} | null> {
  const params = new URLSearchParams({
    limit: String(EARLIER_PAGE_SIZE),
    status: "decided",
  });
  if (opts?.cursor) params.set("cursor", opts.cursor);
  const trimmedQ = opts?.q?.trim();
  if (trimmedQ) params.set("q", trimmedQ);

  const res = await fetch(`/api/decisions/earlier?${params.toString()}`, {
    credentials: "include",
  });
  if (!res.ok) return null;
  const data = await res.json();
  const raw = Array.isArray(data?.items) ? (data.items as EarlierItem[]) : [];
  const nextCursor = typeof data?.next_cursor === "string" ? data.next_cursor : null;
  return {
    items: raw.filter(isArchiveItem),
    nextCursor,
    hasMore: Boolean(data?.has_more) && nextCursor !== null,
  };
}
