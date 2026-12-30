/** Every change to an existing event: the request it becomes, and how to take it back.
 *  Ported from the native app (calendarsend.cpp) so both send the same. */
import { api, type Body } from "./api";
import { attendees, formFor, type When } from "./form";
import { firstDayOf, repeats, startOf } from "./model";
import { addDays, daysBetween, instantIn, isoLocal, localZone, wallIn } from "./time";
import type { CalEvent, FormValues } from "./types";

export interface Change extends When {
  /** move: drag, keys, the new date and time of the details. next: a week on. patch: the editor. */
  kind: "move" | "next" | "delete" | "patch";
  event: CalEvent;
  /** What the editor changed, as the API names it. */
  fields: Body;
  version: number;
}

export interface Undo {
  what: "time" | "patch" | "restore" | "delete";
  id: string;
  occurrence?: string;
  body: Body;
  title: string;
  /** The version the record had before the change. */
  base: number;
}

export interface Done {
  event: CalEvent;
  undo: Undo;
}

export type Scope = "one" | "all";

/** The fields of the editor that differ from what it was opened with. */
export function changedFields(f: FormValues, original: FormValues, event: CalEvent): Body {
  const fields: Body = {};
  if (f.title !== original.title) fields.title = f.title.trim();
  if (f.place !== original.place) fields.location = f.place.trim();
  if (f.notes !== original.notes) fields.notes = f.notes;
  if (f.people !== original.people) fields.attendees = attendees(f.people, event.attendees ?? []);
  if (f.calendarId !== original.calendarId) fields.calendar_id = f.calendarId;
  if (f.repeat !== original.repeat) fields.rrule = f.repeat;
  return fields;
}

export const retimed = (f: FormValues, original: FormValues) =>
  f.allDay !== original.allDay || f.date !== original.date || f.endDate !== original.endDate
  || (!f.allDay && (f.start !== original.start || f.end !== original.end));

/** New times for the record written; for a whole series they move by as much as the occurrence did. */
function times(c: Change, base: CalEvent): Body {
  const series = base.id !== c.event.id || (!!base.rrule && base.start !== c.event.start);
  if (c.startDate) {
    let a = c.startDate;
    let b = c.endDate!;
    if (series && base.all_day) {
      const from = addDays(firstDayOf(base), daysBetween(firstDayOf(c.event), a));
      b = addDays(from, daysBetween(a, b));
      a = from;
    }
    return { start: a, end: b };
  }
  let start = c.start!;
  let end = c.end!;
  if (series && !base.all_day) {
    const zone = base.tzid || localZone();
    const delta = wallIn(c.start!, zone) - wallIn(startOf(c.event), zone);
    start = instantIn(wallIn(startOf(base), zone) + delta, zone);
    end = start + (c.end! - c.start!);
  }
  return { start: isoLocal(start), end: isoLocal(end) };
}

async function send(c: Change, id: string, occurrence: string | undefined, version: number, base: CalEvent): Promise<Done> {
  const undo: Undo = { what: "time", id, body: {}, title: base.title, base: version };
  if (c.kind === "delete") {
    const { event } = await api.remove(id, occurrence, version);
    return { event, undo: { ...undo, what: "restore", occurrence } };
  }
  const body: Body = { version, ...(occurrence ? { occurrence } : {}) };
  const wasAllDay = base.all_day;
  const retime = c.start !== undefined || !!c.startDate;
  const when = retime ? times(c, base) : {};
  let event: CalEvent;
  let back: Undo = { ...undo, body: { start: base.start, end: base.end } };
  if (c.kind === "next") {
    event = await api.move(id, { ...body, shift_days: 7 });
  } else if (c.kind === "move" && wasAllDay === !!c.startDate) {
    event = await api.move(id, { ...body, ...when });
  } else {
    // an edit: only what the person changed
    const before: Body = {};
    const old = base as unknown as Body;
    for (const name of Object.keys(c.fields)) before[name] = old[name];
    Object.assign(body, c.fields);
    if (retime) {
      const allDay = !!c.startDate;
      Object.assign(body, when, { all_day: allDay });
      Object.assign(before, { start: base.start, end: base.end, all_day: wasAllDay });
      if (wasAllDay && !allDay) body.tzid = localZone();
      if (allDay && !wasAllDay) before.tzid = base.tzid;
    }
    back = { ...undo, what: "patch", body: before };
    event = await api.update(id, body);
  }
  return {
    event,
    undo: { ...back, id: event.id, body: { ...back.body, version: event.version } },
  };
}

/** Send *c*; for a repeating event *scope* says this occurrence or the whole series. */
export async function run(c: Change, scope: Scope): Promise<Done> {
  const { event: e } = c;
  if (!repeats(e)) return send(c, e.id, undefined, c.version, e);
  if (scope === "one") {
    // a changed occurrence is a row of its own; an unchanged one is named on its series
    return send(c, e.id, e.parent_id ? undefined : e.recurrence_id, c.version, e);
  }
  const target = e.parent_id || e.id;
  const record = await api.event(target);
  return send(c, target, undefined, e.parent_id ? record.version : c.version, record);
}

export async function takeBack(u: Undo): Promise<CalEvent> {
  if (u.what === "restore") return (await api.restore(u.id, u.occurrence)).event;
  if (u.what === "delete") return (await api.remove(u.id, undefined, u.body.version as number)).event;
  return u.what === "time" ? api.move(u.id, u.body) : api.update(u.id, u.body);
}

/** The stored state of an event someone else changed, as the editor shows it. */
export async function currentForm(c: Change): Promise<FormValues> {
  const record = await api.event(c.event.id);
  // the series: keep this occurrence's own times, with the new version and words
  if (record.rrule) {
    return formFor({ ...record, start: c.event.start, end: c.event.end, recurrence_id: c.event.recurrence_id });
  }
  return formFor(record);
}

