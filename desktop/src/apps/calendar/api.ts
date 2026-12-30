import { withCsrf } from "@/lib/csrf";
import type { Calendar, CalEvent } from "./types";

/** offline: nothing answered. refused: not this account. conflict: somebody changed it first.
 *  gone: no longer there. duplicate: already stored. declined: not accepted. failed: the rest. */
export type Why = "offline" | "refused" | "conflict" | "gone" | "duplicate" | "declined" | "failed";

export class CalError extends Error {
  constructor(readonly why: Why, message: string) {
    super(message);
  }
}

export const saying = (e: unknown) => (e instanceof CalError ? e.message : "Something went wrong.");

async function call<T>(url: string, method = "GET", body?: unknown): Promise<T> {
  const headers: Record<string, string> = { Accept: "application/json" };
  if (body !== undefined) headers["Content-Type"] = "application/json";
  let res: Response;
  try {
    res = await fetch(url, withCsrf({
      method,
      headers,
      credentials: "same-origin",
      ...(body === undefined ? {} : { body: JSON.stringify(body) }),
    }));
  } catch {
    throw new CalError("offline", "The controller cannot be reached.");
  }
  let value: unknown;
  try {
    value = await res.json();
  } catch {
    value = undefined;
  }
  if (!res.ok) {
    const answer = (value ?? {}) as { error?: unknown; current?: unknown };
    const said = typeof answer.error === "string" ? answer.error : "";
    if (res.status === 401 || res.status === 403) {
      throw new CalError("refused", "This account may not see the calendar.");
    }
    if (res.status === 409 && answer.current) throw new CalError("conflict", "Somebody else changed it first.");
    if (res.status === 409 && said.includes("ical_uid")) throw new CalError("duplicate", said);
    if (res.status === 404) throw new CalError("gone", "It is no longer there.");
    if (res.status >= 500) throw new CalError("failed", "The controller had a problem.");
    throw new CalError("declined", said || "The controller did not accept that.");
  }
  if (value === null || typeof value !== "object") {
    throw new CalError("failed", "The controller answered in a way this app cannot read.");
  }
  return value as T;
}

async function list<T>(url: string): Promise<T[]> {
  const value = await call<unknown>(url);
  if (!Array.isArray(value)) {
    throw new CalError("failed", "The controller answered in a way this app cannot read.");
  }
  return value as T[];
}

const EVENTS = "/api/calendar/events";
const one = (id: string) => `${EVENTS}/${encodeURIComponent(id)}`;

function query(parts: Record<string, string | number | undefined>): string {
  const set = new URLSearchParams();
  for (const [k, v] of Object.entries(parts)) if (v !== undefined && v !== "") set.set(k, String(v));
  const text = set.toString();
  return text ? `?${text}` : "";
}

export type Body = Record<string, unknown>;

export const api = {
  calendars: () => list<Calendar>("/api/calendar/calendars"),
  createCalendar: (body: Body) => call<Calendar>("/api/calendar/calendars", "POST", body),
  events: (start: string, end: string) => list<CalEvent>(`${EVENTS}${query({ start, end })}`),
  event: (id: string) => call<CalEvent>(one(id)),
  create: (body: Body) => call<CalEvent>(EVENTS, "POST", body),
  update: (id: string, body: Body) => call<CalEvent>(one(id), "PATCH", body),
  move: (id: string, body: Body) => call<CalEvent>(`${one(id)}/move`, "POST", body),
  remove: (id: string, occurrence: string | undefined, version: number) =>
    call<{ event: CalEvent }>(`${one(id)}${query({ occurrence, version })}`, "DELETE"),
  restore: (id: string, occurrence: string | undefined) =>
    call<{ event: CalEvent }>(`${one(id)}/restore${query({ occurrence })}`, "POST"),
};
