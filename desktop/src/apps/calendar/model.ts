/** The loaded events as the views need them. */
import type { Tone } from "@/components/look/tone";
import { addDays, dayKey, dayStart, isoLocal, showTime, clock, timeText, weekOf, weekdayName, addMonths } from "./time";
import type { Calendar, CalEvent, View } from "./types";

/** One name per thing on screen: an unchanged occurrence shares its series' id. */
export function keyOf(e: CalEvent): string {
  if (!e.recurrence_id || e.parent_id) return e.id;
  return `${e.id}.${e.recurrence_id.slice(0, 10).replace(/-/g, "")}`;
}
export const repeats = (e: CalEvent) => !!e.rrule || !!e.parent_id;

export const startOf = (e: CalEvent) => (e.all_day ? dayStart(e.start) : Date.parse(e.start));
export const endOf = (e: CalEvent) => (e.all_day ? dayStart(e.end) : Date.parse(e.end));
export const firstDayOf = (e: CalEvent) => (e.all_day ? e.start : dayKey(new Date(startOf(e))));
export const afterDayOf = (e: CalEvent) =>
  e.all_day ? e.end : addDays(dayKey(new Date(Math.max(startOf(e), endOf(e) - 1))), 1);
export const onDay = (e: CalEvent, day: string) => firstDayOf(e) <= day && afterDayOf(e) > day;

export const rangeText = (e: CalEvent) =>
  e.all_day ? "All day" : `${timeText(startOf(e))} - ${timeText(endOf(e))}`;

/** The stored colour as one of the theme's named hues, so it reads in light and dark. */
export function toneOf(stored: string | undefined): Tone {
  let hex = (stored ?? "").replace("#", "");
  if (hex.length === 3) hex = [...hex].map((c) => c + c).join("");
  if (!/^[0-9a-f]{6}$/i.test(hex)) return "grey";
  const [r = 0, g = 0, b = 0] = [0, 2, 4].map((i) => parseInt(hex.slice(i, i + 2), 16) / 255);
  const max = Math.max(r, g, b);
  const d = max - Math.min(r, g, b);
  if (max === 0 || d / max < 0.2) return "grey";
  const h = 60 * (max === r ? ((g - b) / d + 6) % 6 : max === g ? (b - r) / d + 2 : (r - g) / d + 4);
  if (h < 15 || h >= 345) return "red";
  if (h < 45) return max < 0.6 ? "brown" : "orange";
  if (h < 70) return "yellow";
  if (h < 165) return "green";
  if (h < 200) return "teal";
  if (h < 245) return "blue";
  return h < 295 ? "purple" : "pink";
}

export function personText(e: CalEvent): string {
  const [first] = e.attendees ?? [];
  if (!first) return "";
  const name = first.name || first.email;
  return e.attendees!.length === 1 ? name : `${name} and ${e.attendees!.length - 1} more`;
}

export interface Item {
  event: CalEvent;
  key: string;
  title: string;
  time: string;
  person: string;
  tone: Tone;
  /** The whole event in words, for a screen reader. */
  name: string;
}

export function itemOf(e: CalEvent, day: string, calendars: Calendar[]): Item {
  const person = personText(e);
  const time = rangeText(e);
  const name = [e.title, e.all_day ? "all day" : time.replace(/ - /, "-"), weekdayName(day), person]
    .filter(Boolean)
    .join(" ");
  return {
    event: e,
    key: keyOf(e),
    title: e.title,
    time,
    person,
    tone: toneOf(calendars.find((c) => c.id === e.calendar_id)?.color),
    name: repeats(e) ? `${name}, repeats` : name,
  };
}

/** Without hidden calendars, each event once, in time order. */
export function shownEvents(lists: CalEvent[][], hidden: ReadonlySet<string>): CalEvent[] {
  const seen = new Map<string, CalEvent>();
  for (const e of lists.flat()) if (!hidden.has(e.calendar_id) && !seen.has(keyOf(e))) seen.set(keyOf(e), e);
  return [...seen.values()].sort((a, b) => startOf(a) - startOf(b) || a.title.localeCompare(b.title));
}

/** The first day shown and the day after the last one. */
export function rangeFor(view: View, anchor: string): [string, string] {
  if (view === "day") return [anchor, addDays(anchor, 1)];
  const first = weekOf(view === "month" ? `${anchor.slice(0, 8)}01` : anchor);
  return [first, addDays(first, view === "month" ? 42 : 7)];
}

export const isoDay = (key: string) => isoLocal(dayStart(key));

/** The side list shows tomorrow while today is chosen (today is in the grid); the phone the chosen day. */
export const agendaDay = (selected: string, today: string, compact: boolean) =>
  !compact && selected === today ? addDays(today, 1) : selected;

export function agendaTitle(day: string, today: string): string {
  if (day === today) return "Today";
  const d = new Date(dayStart(day));
  if (day === addDays(today, 1)) return `Tomorrow (${weekdayName(day).slice(0, 3)} ${d.getDate()})`;
  return `${weekdayName(day)} ${d.getDate()} ${d.toLocaleString("en-US", { month: "long" })}`;
}

export function viewTitle(view: View, anchor: string): string {
  const full = (key: string, short = false) => {
    const d = new Date(dayStart(key));
    return `${d.toLocaleString("en-US", { month: short ? "short" : "long" })} ${d.getFullYear()}`;
  };
  if (view === "day") return `${new Date(dayStart(anchor)).getDate()} ${full(anchor)}`;
  if (view === "week") {
    const [a] = rangeFor("week", anchor);
    const b = addDays(a, 6);
    if (a.slice(0, 4) !== b.slice(0, 4)) return `${full(a, true)} - ${full(b, true)}`;
    if (a.slice(0, 7) !== b.slice(0, 7)) return `${full(a, true).split(" ")[0]} - ${full(b, true)}`;
  }
  return full(anchor);
}

export const stepBy = (view: View, anchor: string, n: number) =>
  view === "month" ? addMonths(anchor, n) : addDays(anchor, n * (view === "day" ? 1 : 7));

export const hourLabel = (hour: number) => showTime(clock(new Date(2000, 0, 1, hour).getTime()));
