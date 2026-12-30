export type ServerStatus = "running" | "stopped" | "failed";

export interface MCPServer {
  id: string;
  name: string;
  version: string;
  description: string;
  transport: string;
  status: ServerStatus;
  pid: number | null;
  lastStartedAt: number | null;
  lastExitCode: number | null;
  lastError: string | null;
}

export interface Attachment {
  id: number;
  scope_kind: "all" | "agent" | "group";
  scope_id: string | null;
  allowed_tools: string[];
  allowed_resources: string[];
}

export interface Tool {
  name: string;
  description: string;
}

/** Somebody who can be given access; `id` is what the controller compares. */
export interface Scope {
  id: string;
  label: string;
}

export interface LogEntry {
  idx?: number;
  ts: number;
  level: string;
  line: string;
}

export type ServerAction = "start" | "stop" | "restart";
export type DetailTab = "overview" | "permissions" | "env" | "config" | "logs" | "used-by";

export const STATUS_LABEL: Record<ServerStatus, string> = { running: "Running", stopped: "Stopped", failed: "Failed" };
export const STATUS_ORDER: ServerStatus[] = ["running", "failed", "stopped"];

export function scopeLabel(a: Pick<Attachment, "scope_kind" | "scope_id">): string {
  if (a.scope_kind === "all") return "All agents";
  return `${a.scope_kind === "agent" ? "Agent" : "Group"}: ${a.scope_id}`;
}
