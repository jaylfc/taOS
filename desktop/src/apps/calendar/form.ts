/** The editor's values, and what they become on the wire. */
import { afterDayOf, endOf, firstDayOf, keyOf, startOf } from "./model";
import { addDays, clock, dayKey, daysBetween, instantOfClock, isDay, shortDate } from "./time";
import type { Calendar, CalEvent, FormValues, Person } from "./types";

export const defaultCalendar = (calendars: Calendar[]) =>
  (calendars.find((c) => c.is_default) ?? calendars[0])?.id ?? "";

/** A new event: at *row* of the grid, else in the next hour today, else at nine. */
export function blank(day: string, today: string, calendars: Calendar[], at?: number): FormValues {
  let minutes = 9 * 60;
  if (at !== undefined) {
    const d = new Date(at);
    minutes = d.getHours() * 60 + d.getMinutes();
  } else if (day === today) {
    minutes = Math.min(23, new Date().getHours() + 1) * 60;
  }
  const hhmm = (m: number) => clock(new Date(2000, 0, 1, Math.floor(m / 60) % 24, m % 60).getTime());
  const end = minutes + 60;
  return {
    key: "", title: "", allDay: false, date: day, endDate: addDays(day, end >= 24 * 60 ? 1 : 0),
    start: hhmm(minutes), end: hhmm(end), place: "", notes: "", people: "",
    calendarId: defaultCalendar(calendars), repeat: "", version: 0,
  };
}

export const peopleText = (people: Person[]) =>
  people
    .map((p) => (!p.email ? p.name : !p.name ? p.email : `${p.name} <${p.email}>`))
    .join(", ");

export function formFor(e: CalEvent): FormValues {
  return {
    key: keyOf(e),
    title: e.title,
    allDay: e.all_day,
    date: firstDayOf(e),
    // an all-day event's stored end is the day after; the form shows its last day
    endDate: e.all_day ? addDays(afterDayOf(e), -1) : dayKey(new Date(endOf(e))),
    start: e.all_day ? "09:00" : clock(startOf(e)),
    end: e.all_day ? "10:00" : clock(endOf(e)),
    place: e.location ?? "",
    notes: e.notes ?? "",
    people: peopleText(e.attendees ?? []),
    calendarId: e.calendar_id,
    repeat: e.rrule ?? "",
    version: e.version,
  };
}

/** "Sam Chen <sam@x>, pat@x" -> attendees; a person already on the event keeps their answer. */
export function attendees(text: string, before: Person[]): Person[] {
  return text.split(",").flatMap((part) => {
    let name = part.trim();
    let email = "";
    const angled = /^(.*)<([^>]*)>$/.exec(name);
    if (angled) {
      name = angled[1]!.trim();
      email = angled[2]!.trim();
    } else if (name.includes("@")) {
      email = name;
      name = "";
    }
    if (!name && !email) return [];
    const old = before.find((p) => p.email === email && (email !== "" || p.name === name));
    return [{ name, email, status: old?.status ?? "pending" }];
  });
}

/** New times of an event: instants for a timed one, dates (end exclusive) for an all-day one. */
export interface When {
  start?: number;
  end?: number;
  startDate?: string;
  endDate?: string;
}

/** The times of a form, or a problem in words. */
export function timesOf(f: FormValues): When | string {
  if (!isDay(f.date)) return `Enter a date, for example ${shortDate(dayKey(new Date()))}.`;
  const last = isDay(f.endDate) ? f.endDate : f.date;
  if (f.allDay) {
    if (daysBetween(f.date, last) < 0) return "The last day is before the first.";
    return { startDate: f.date, endDate: addDays(last, 1) };
  }
  if (!/^\d\d:\d\d/.test(f.start) || !/^\d\d:\d\d/.test(f.end)) return "Enter times like 09:30.";
  const start = instantOfClock(f.date, f.start);
  const end = instantOfClock(last, f.end);
  return end < start ? "The end is before the start." : { start, end };
}

export const REPEATS = [
  { value: "", text: "Never" },
  { value: "FREQ=DAILY", text: "Every day" },
  { value: "FREQ=WEEKLY", text: "Every week" },
  { value: "FREQ=MONTHLY", text: "Every month" },
  { value: "FREQ=YEARLY", text: "Every year" },
];

/** A new first day takes the last one with it. */
export function withValue<K extends keyof FormValues>(f: FormValues, field: K, value: FormValues[K]): FormValues {
  const next = { ...f, [field]: value };
  if (field === "date" && isDay(value as string) && isDay(f.date) && isDay(f.endDate)) {
    next.endDate = addDays(f.endDate, daysBetween(f.date, value as string));
  }
  return next;
}

/** Somebody else changed the event: show theirs where nothing was typed here. */
export function merged(typed: FormValues, original: FormValues, current: FormValues): FormValues {
  const out = { ...typed } as unknown as Record<string, unknown>;
  for (const [field, value] of Object.entries(current)) {
    const f = field as keyof FormValues;
    if (f !== "key" && typed[f] === original[f]) out[f] = value;
  }
  out.version = current.version;
  return out as unknown as FormValues;
}
