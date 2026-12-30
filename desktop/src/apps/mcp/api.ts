// What the controller answers (tinyagentos/routes/mcp.py), read in one place.
import type { Attachment, LogEntry, MCPServer, Scope, ServerAction, ServerStatus, Tool } from "./types";

type Raw = Record<string, unknown>;
const list = (v: unknown): Raw[] => (Array.isArray(v) ? (v as Raw[]) : []);
const text = (v: unknown): string => (typeof v === "string" ? v : "");
const number = (v: unknown): number | null => (typeof v === "number" ? v : null);

const at = (id: string, rest = "") => `/api/mcp/servers/${encodeURIComponent(id)}${rest}`;

/** Asks the controller; what goes wrong is thrown as words for the page. */
async function ask(url: string, failed: string, init?: RequestInit): Promise<Raw> {
  let res: Response;
  try {
    res = await fetch(url, { ...init, headers: { Accept: "application/json", ...init?.headers } });
  } catch {
    throw new Error(`${failed} The controller cannot be reached.`);
  }
  if (res.status === 403) throw new Error(`${failed} Only an administrator can do this.`);
  if (!res.ok) {
    const reason = await res.json().then((b) => (typeof b?.error === "string" ? b.error : ""), () => "");
    throw new Error(res.status === 400 && reason ? `${failed} ${reason}` : failed);
  }
  return (await res.json().catch(() => ({}))) as Raw;
}

const send = (method: string, body: object): RequestInit => ({
  method, headers: { "Content-Type": "application/json" }, body: JSON.stringify(body),
});

// how a program ends when it is stopped on purpose (SIGTERM, then SIGKILL)
const STOPPED_BY_US = [0, -15, -9, 143, 137];

function statusOf(s: Raw): ServerStatus {
  if (s.running) return "running";
  const code = number(s.last_exit_code);
  return text(s.last_error) || (code !== null && !STOPPED_BY_US.includes(code)) ? "failed" : "stopped";
}

export async function getServers(): Promise<MCPServer[]> {
  const answer = await ask("/api/mcp/servers", "Could not load MCP servers.");
  return list(answer.servers).map((s) => ({
    id: text(s.id),
    name: text(s.name) || text(s.id),
    version: text(s.version),
    description: text(s.description),
    transport: text(s.transport),
    status: statusOf(s),
    pid: number(s.pid),
    lastStartedAt: number(s.last_started_at),
    lastExitCode: number(s.last_exit_code),
    lastError: text(s.last_error) || null,
  }));
}

export const runServer = (id: string, action: ServerAction) =>
  ask(at(id, `/${action}`), `Could not ${action} the server.`, { method: "POST" });

export async function uninstallServer(id: string): Promise<{ agents: number; secrets: number }> {
  const report = await ask(at(id), "Could not uninstall the server.", { method: "DELETE" });
  return { agents: list(report.agents_affected).length, secrets: number(report.env_secrets_dropped) ?? 0 };
}

export async function getAttachments(id: string): Promise<Attachment[]> {
  const answer = await ask(at(id, "/permissions"), "Could not load who has access.");
  return list(answer.attachments) as unknown as Attachment[];
}

export const addAttachment = (id: string, body: Omit<Attachment, "id">) =>
  ask(at(id, "/permissions"), "Could not give access.", send("POST", body));

export const removeAttachment = (id: string, attachment: number) =>
  ask(at(id, `/permissions/${attachment}`), "Could not remove the access.", { method: "DELETE" });

/** The tools the Store names for this server. Most name none. */
export async function getTools(id: string): Promise<Tool[]> {
  const answer = await ask(at(id, "/capabilities"), "Could not load the tools.");
  return (Array.isArray(answer.capabilities) ? answer.capabilities : []).flatMap((c: unknown) => {
    if (typeof c === "string") return [{ name: c, description: "" }];
    const o = (c ?? {}) as Raw;
    return text(o.name) && o.type !== "resource" ? [{ name: text(o.name), description: text(o.description) }] : [];
  });
}

export async function getAgents(): Promise<Scope[]> {
  const answer: unknown = await ask("/api/agents", "Could not load the agents.");
  return list(Array.isArray(answer) ? answer : (answer as Raw).agents)
    .map((a) => ({ id: text(a.name), label: text(a.display_name) || text(a.name) })).filter((a) => a.id);
}

/** Rights compare a group by its name, not by its number. */
export async function getGroups(): Promise<Scope[]> {
  const answer: unknown = await ask("/api/relationships/groups", "Could not load the groups.");
  return list(answer).map((g) => ({ id: text(g.name), label: text(g.name) })).filter((g) => g.id);
}

export async function getEnvNames(id: string): Promise<string[]> {
  const answer = await ask(at(id, "/env"), "Could not load the environment values.");
  return Array.isArray(answer.env_keys) ? answer.env_keys.map(String) : [];
}

export const saveEnv = (id: string, env: Record<string, string>) =>
  ask(at(id, "/env"), "Could not save.", send("PUT", { env }));

export async function getConfig(id: string): Promise<object> {
  const answer = await ask(at(id, "/config"), "Could not load the configuration.");
  return (answer.config ?? {}) as object;
}

export const saveConfig = (id: string, config: object) =>
  ask(at(id, "/config"), "Could not save.", send("PUT", { config }));

export async function getUsers(id: string): Promise<Pick<Attachment, "scope_kind" | "scope_id">[]> {
  const answer = await ask(at(id, "/used-by"), "Could not load who can use this server.");
  return list(answer.agents) as unknown as Pick<Attachment, "scope_kind" | "scope_id">[];
}

/** The newest lines the controller keeps for a running server. */
export async function getLogs(id: string): Promise<LogEntry[]> {
  const answer = await ask(at(id, "/logs?limit=1000"), "Could not load the log.");
  return list(answer.logs).map(readLog);
}

export const logStream = (id: string) => at(id, "/logs/stream");

export const readLog = (e: Raw): LogEntry => ({ idx: number(e.idx) ?? undefined, ts: number(e.ts) ?? 0, level: text(e.level), line: text(e.line) });

export const words = (e: unknown): string => (e instanceof Error ? e.message : "Something went wrong.");
