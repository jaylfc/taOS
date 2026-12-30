/** A new event. A repeat after a lost answer must not make it twice: the editor's draft keeps one
 *  `ical_uid` and one calendar, the engine refuses the same uid twice in a calendar, and what was
 *  stored is then brought up to what is typed now. */
import { api, CalError, type Body } from "./api";
import type { Undo } from "./changes";
import { attendees, defaultCalendar, timesOf } from "./form";
import { isoDay } from "./model";
import { addDays, isoLocal, localZone } from "./time";
import type { CalEvent, FormValues } from "./types";

export interface Draft {
  uid: string;
  /** Where the first attempt went. */
  calendarId?: string;
  /** The day of the first attempt, so a later retry can find what was stored. */
  date?: string;
}

export const newDraft = (): Draft => ({
  uid: globalThis.crypto?.randomUUID?.() ?? `web-${Date.now()}-${Math.random().toString(36).slice(2)}`,
});

function body(f: FormValues): Body {
  const when = timesOf(f);
  if (typeof when === "string") throw new CalError("declined", when);
  return {
    title: f.title.trim(),
    all_day: f.allDay,
    location: f.place.trim(),
    notes: f.notes,
    attendees: attendees(f.people, []),
    ...(f.allDay
      ? { start: when.startDate, end: when.endDate }
      : { start: isoLocal(when.start!), end: isoLocal(when.end!), tzid: localZone() }),
  };
}

/** The first calendar, made when there is none. Asked again first: another window may have made it. */
async function firstCalendar(): Promise<string> {
  const have = defaultCalendar(await api.calendars());
  return have || (await api.createCalendar({ name: "Calendar", is_default: true })).id;
}

export async function create(f: FormValues, draft: Draft): Promise<{ event: CalEvent; undo: Undo }> {
  const wanted = body(f);
  const retry = draft.calendarId !== undefined;
  draft.date ??= f.date;
  draft.calendarId ??= f.calendarId || (await firstCalendar());
  let event: CalEvent;
  try {
    event = await api.create({
      ...wanted, calendar_id: draft.calendarId, ical_uid: draft.uid,
      ...(f.repeat ? { rrule: f.repeat } : {}),
    });
  } catch (e) {
    if (!(e instanceof CalError && e.why === "duplicate" && retry)) throw e;
    // stored by the attempt whose answer was lost: find it, and save what is typed now onto it
    const baseDate = draft.date ?? f.date;
    const around = await api.events(isoDay(addDays(baseDate, -400)), isoDay(addDays(baseDate, 400)));
    const stored = around.find((x) => x.ical_uid === draft.uid);
    if (!stored) throw e;
    const record = await api.event(stored.id);
    event = await api.update(record.id, {
      ...wanted, version: record.version, rrule: f.repeat,
      calendar_id: f.calendarId || draft.calendarId,
    });
  }
  return { event, undo: { what: "delete", id: event.id, body: { version: event.version }, title: event.title, base: event.version } };
}
