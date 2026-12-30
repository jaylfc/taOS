/** A stand-in for /api/calendar that keeps versions, the unique ical_uid and soft delete. */
import { vi } from "vitest";

export interface Row {
  [key: string]: any;
  id: string;
}
export interface Sent {
  method: string;
  url: string;
  path: string;
  body?: any;
}

export function fakeEngine(seed: { calendars?: Row[]; events?: Row[] } = {}) {
  const calendars: Row[] = seed.calendars ?? [];
  const events: Row[] = seed.events ?? [];
  const sent: Sent[] = [];
  let n = 0;
  /** Runs before a request is answered; may throw (network) or give the answer itself. */
  let hook: ((s: Sent, answer: () => Response) => Response | Promise<Response> | undefined) | null = null;

  const json = (value: unknown, status = 200) =>
    new Response(JSON.stringify(value), { status, headers: { "Content-Type": "application/json" } });

  const route = (s: Sent): Response => {
    const url = new URL(s.url, "http://x");
    const parts = url.pathname.replace("/api/calendar/", "").split("/");
    if (parts[0] === "calendars") {
      if (s.method === "GET") return json(calendars);
      const made = { color: "#3b82f6", is_default: false, ...s.body, id: `cal-${++n}` };
      calendars.push(made);
      return json(made);
    }
    const [, id, verb] = parts;
    if (!id) {
      if (s.method === "GET") {
        const from = Date.parse(url.searchParams.get("start")!);
        const to = Date.parse(url.searchParams.get("end")!);
        return json(events.filter((e) => !e.deleted && Date.parse(e.start) < to && Date.parse(e.end) >= from));
      }
      if (events.some((e) => e.calendar_id === s.body.calendar_id && e.ical_uid === s.body.ical_uid)) {
        return json({ error: "the calendar already has an event with this ical_uid" }, 409);
      }
      const made = { ...s.body, id: `evt-${++n}`, version: 1 };
      events.push(made);
      return json(made);
    }
    const event = events.find((e) => e.id === id);
    if (!event) return json({ error: "not found" }, 404);
    if (s.method === "GET") return json(event);
    const version = Number(s.body?.version ?? url.searchParams.get("version") ?? event.version);
    if (version !== event.version) return json({ error: "version conflict", current: event }, 409);
    event.version += 1;
    if (s.method === "DELETE") {
      event.deleted = true;
      return json({ status: "deleted", event });
    }
    if (verb === "restore") {
      event.deleted = false;
      return json({ status: "restored", event });
    }
    const { version: _v, shift_days, occurrence: _o, ...changes } = s.body;
    if (shift_days) {
      for (const k of ["start", "end"]) {
        const d = new Date(event[k]);
        d.setDate(d.getDate() + shift_days);
        event[k] = d.toISOString();
      }
    }
    Object.assign(event, changes);
    return json(event);
  };

  const fetch = vi.fn(async (input: RequestInfo | URL, init: RequestInit = {}) => {
    const s: Sent = {
      method: init.method ?? "GET",
      url: String(input),
      path: String(input).split("?")[0]!,
      body: init.body ? JSON.parse(String(init.body)) : undefined,
    };
    sent.push(s);
    const answer = () => route(s);
    return (await hook?.(s, answer)) ?? answer();
  });
  vi.stubGlobal("fetch", fetch);

  return {
    calendars, events, sent, fetch, json,
    writes: () => sent.filter((s) => s.method !== "GET"),
    on(next: typeof hook) {
      hook = next;
    },
  };
}

export const WORK = { id: "cal-work", name: "Work", color: "#1f6fe0", is_default: true };
export const HOME = { id: "cal-home", name: "Personal", color: "#2b7d3b", is_default: false };

export function timed(id: string, title: string, day: string, from: string, to: string, extra: object = {}): Row {
  return {
    id, title, calendar_id: WORK.id, all_day: false, tzid: "Europe/London",
    start: `${day}T${from}:00+00:00`, end: `${day}T${to}:00+00:00`, version: 1,
    location: "", notes: "", attendees: [], rrule: "", parent_id: "", ...extra,
  };
}
