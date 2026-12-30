import type { Decision } from "./types";

export function toMillis(ts: number | string): number {
  if (typeof ts === "number") return ts < 1e12 ? ts * 1000 : ts;
  const parsed = Date.parse(ts);
  return Number.isNaN(parsed) ? Date.now() : parsed;
}

export function relativeTime(ts: number | string): string {
  const diff = Date.now() - toMillis(ts);
  const mins = Math.floor(diff / 60_000);
  if (mins < 1) return "just now";
  if (mins < 60) return `${mins}m ago`;
  const hrs = Math.floor(mins / 60);
  if (hrs < 24) return `${hrs}h ago`;
  const days = Math.floor(hrs / 24);
  return `${days}d ago`;
}

export function asDecisionList(data: unknown): Decision[] {
  if (Array.isArray(data)) return data as Decision[];
  if (data && Array.isArray((data as { items?: unknown }).items)) {
    return (data as { items: Decision[] }).items;
  }
  return [];
}

export function answerLabel(decision: Decision): string {
  const value = decision.answer?.value;
  if (value == null) return "—";
  const values = Array.isArray(value) ? value : [value];
  const labels = values.map((v) => {
    const opt = decision.options.find((o) => o.value === v);
    return opt ? opt.label : v;
  });
  let text = labels.join(", ");
  if (decision.answer?.note) {
    text = `${text} (${decision.answer.note})`;
  }
  return text;
}

export function agentDisplay(decision: Decision): string {
  const name = decision.from_name?.trim();
  if (name) return name;
  return decision.from_agent.startsWith("@") ? decision.from_agent : `@${decision.from_agent}`;
}

export function withdrawnByDisplay(decision: Decision): string {
  const by = decision.withdrawn_by?.trim();
  return by && by !== decision.from_agent ? decision.withdrawn_by_name?.trim() || by : agentDisplay(decision);
}

/** When it was answered or withdrawn; when it was asked while it is open. */
export function lastChange(decision: Decision): number | string {
  return decision.answer?.answered_at || decision.withdrawn_at || decision.created_at;
}
