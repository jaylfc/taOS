import type { Decision } from "./types";
import type { EarlierItem } from "./EarlierDetail";

export async function fetchEarlierPage(cursor?: string | null): Promise<{
  requests: EarlierItem[];
  decisions: Decision[];
  nextCursor: string | null;
} | null> {
  const url = cursor
    ? `/api/decisions/earlier?limit=50&cursor=${encodeURIComponent(cursor)}`
    : "/api/decisions/earlier?limit=50";
  const res = await fetch(url, { credentials: "include" });
  if (!res.ok) return null;
  const data = await res.json();
  const items = Array.isArray(data?.items) ? (data.items as EarlierItem[]) : [];
  return {
    requests: items.filter((it) => it.kind === "scope_request" || it.kind === "auth_request"),
    decisions: items.filter((it) => it.kind === "decision" || it.kind === "pairing") as unknown as Decision[],
    nextCursor: typeof data?.next_cursor === "string" ? data.next_cursor : null,
  };
}
