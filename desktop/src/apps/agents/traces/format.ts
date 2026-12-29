import {
  AlertCircle, Brain, Cpu, GitPullRequest, MessageSquare, Shield, Undo2, Wrench, Zap,
} from "lucide-react";

export interface TraceEvent {
  id: string;
  kind: string;
  trace_id: string | null;
  created_at: number;
  model: string | null;
  duration_ms: number | null;
  tokens_in: number | null;
  tokens_out: number | null;
  cost_usd: number | null;
  error: string | null;
  payload: Record<string, unknown>;
}

export interface OtelSpan {
  span_id: string;
  trace_id: string;
  parent_span_id: string | null;
  name: string;
  start_time_ns: number;
  end_time_ns: number;
  status_code: string | null;
}

export function fmtMs(ms: number | null): string {
  if (ms === null) return "";
  return ms < 1000 ? `${ms}ms` : `${(ms / 1000).toFixed(1)}s`;
}

export function fmtCost(usd: number | null): string {
  if (!usd) return "";
  return usd < 0.001 ? `$${(usd * 1000).toFixed(3)}m` : `$${usd.toFixed(4)}`;
}

export function fmtTime(ts: number): string {
  const delta = Date.now() - ts * 1000;
  if (delta < 60_000) return "just now";
  if (delta < 3_600_000) return `${Math.floor(delta / 60_000)}m ago`;
  if (delta < 86_400_000) return `${Math.floor(delta / 3_600_000)}h ago`;
  return new Date(ts * 1000).toLocaleString();
}

export const KIND_ICON: Record<string, React.ComponentType<{ size?: number; className?: string }>> = {
  llm_call: Cpu,
  tool_call: Wrench,
  tool_result: Wrench,
  reasoning: Brain,
  message_in: MessageSquare,
  message_out: MessageSquare,
  error: AlertCircle,
  lifecycle: Zap,
  reasoning_audit: Shield,
  external_write: GitPullRequest,
  local_fix: Undo2,
};

export const KIND_COLOR: Record<string, string> = {
  llm_call: "text-accent-strong",
  tool_call: "text-[var(--color-shell-hue-orange)]",
  tool_result: "text-[var(--color-shell-hue-green)]",
  reasoning: "text-accent-strong",
  message_in: "text-shell-text-secondary",
  message_out: "text-shell-text-secondary",
  error: "text-[var(--color-shell-hue-red)]",
  lifecycle: "text-shell-text-tertiary",
  reasoning_audit: "text-shell-text-secondary",
  external_write: "text-accent-strong",
  local_fix: "text-[var(--color-shell-hue-orange)]",
};

// Kind filter for the trace list. The taOS agent's audit rows (spec
// section 4) get their own entries so its actions can be read on their own.
export const KIND_FILTERS: { value: string; label: string }[] = [
  { value: "", label: "All events" },
  { value: "external_write", label: "External writes" },
  { value: "local_fix", label: "Local fixes" },
  { value: "llm_call", label: "LLM calls" },
  { value: "tool_call", label: "Tool calls" },
  { value: "error", label: "Errors" },
];

export function kindLabel(evt: TraceEvent): string {
  if (evt.kind === "llm_call" && evt.model) {
    return evt.model.split("/").pop() ?? evt.model;
  }
  if (evt.kind === "external_write") {
    const p = evt.payload as { action?: string; state?: string };
    return p.state ? `${p.action ?? "external write"} (${p.state})` : (p.action ?? "external write");
  }
  if (evt.kind === "local_fix") {
    const p = evt.payload as { tool?: string; target?: string };
    return `local fix: ${p.tool ?? ""}${p.target ? ` on ${p.target}` : ""}`;
  }
  if (evt.kind === "tool_call" || evt.kind === "tool_result") {
    const tool = (evt.payload as { tool?: string }).tool;
    return tool ? `${evt.kind.replace("_", " ")} — ${tool}` : evt.kind.replace("_", " ");
  }
  return evt.kind.replace("_", " ");
}
