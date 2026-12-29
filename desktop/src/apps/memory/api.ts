import { withCsrf } from "@/lib/csrf";

/** offline: nothing answered. refused: not this account. failed: the controller
 *  had a problem. unread: it answered with something else than expected.
 *  declined: it did not accept what was asked. */
export type Why = "offline" | "refused" | "failed" | "unread" | "declined";

export class Refusal extends Error {
  constructor(readonly why: Why) {
    super(why);
  }
}

/** Never the server's own words: they can quote what is private. */
export function sayWhy(why: Why): string {
  if (why === "offline") return "The controller cannot be reached.";
  if (why === "refused") return "Only an administrator can see this.";
  if (why === "unread") return "The controller answered in a way this app cannot read.";
  return "The controller had a problem.";
}

export const whyOf = (e: unknown): Why => (e instanceof Refusal ? e.why : "failed");

/** The controller may or may not have done it. */
export const unsure = (e: unknown) => ["offline", "failed", "unread"].includes(whyOf(e));

export async function call<T>(url: string, method = "GET", body?: unknown): Promise<T> {
  const headers: Record<string, string> = { Accept: "application/json" };
  if (body !== undefined) headers["Content-Type"] = "application/json";
  const init: RequestInit = {
    method,
    headers,
    credentials: "same-origin",
    ...(body === undefined ? {} : { body: JSON.stringify(body) }),
  };
  let res: Response;
  try {
    res = await fetch(url, withCsrf(init));
  } catch {
    throw new Refusal("offline");
  }
  if (!res.ok) {
    if (res.status === 401 || res.status === 403) throw new Refusal("refused");
    throw new Refusal(res.status >= 500 ? "failed" : "declined");
  }
  let value: unknown;
  try {
    value = await res.json();
  } catch {
    throw new Refusal("unread");
  }
  if (value === null || typeof value !== "object") throw new Refusal("unread");
  return value as T;
}

/** A list, or nothing that can be called one. */
export async function list<T>(url: string): Promise<T[]> {
  const value = await call<unknown>(url);
  if (!Array.isArray(value)) throw new Refusal("unread");
  return value as T[];
}

export const agentConfigUrl = (name: string) => `/api/agents/${encodeURIComponent(name)}/memory-config`;
