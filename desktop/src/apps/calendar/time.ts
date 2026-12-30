/** Days are `YYYY-MM-DD` keys, instants are milliseconds. "Local" is the browser's zone. */

export const HOUR = 3_600_000;
export const MONTHS = [
  "January", "February", "March", "April", "May", "June",
  "July", "August", "September", "October", "November", "December",
];
export const WEEKDAYS = ["Sunday", "Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday"];

const two = (n: number) => String(n).padStart(2, "0");

export const dayKey = (d: Date) => `${d.getFullYear()}-${two(d.getMonth() + 1)}-${two(d.getDate())}`;

/** A key as a LOCAL date (never UTC, or the day slips west of Greenwich). */
export function dateOf(key: string): Date {
  const [y = NaN, m = NaN, d = NaN] = key.split("-").map(Number);
  return new Date(y, m - 1, d);
}

export const isDay = (key: string) => /^\d{4}-\d{2}-\d{2}$/.test(key) && dayKey(dateOf(key)) === key;

export function addDays(key: string, n: number): string {
  const d = dateOf(key);
  d.setDate(d.getDate() + n);
  return dayKey(d);
}

export function addMonths(key: string, n: number): string {
  const d = dateOf(key);
  const first = new Date(d.getFullYear(), d.getMonth() + n, 1);
  const last = new Date(first.getFullYear(), first.getMonth() + 1, 0).getDate();
  first.setDate(Math.min(d.getDate(), last));
  return dayKey(first);
}

export function daysBetween(a: string, b: string): number {
  return Math.round((dateOf(b).getTime() - dateOf(a).getTime()) / (24 * HOUR));
}

/** First day of the week, 0 = Sunday, from the browser's language; Monday when it does not say. */
export function weekStartsOn(): number {
  try {
    const locale = new Intl.Locale(navigator.language) as Intl.Locale & {
      weekInfo?: { firstDay: number };
      getWeekInfo?: () => { firstDay: number };
    };
    const first = (locale.getWeekInfo?.() ?? locale.weekInfo)?.firstDay;
    return first === undefined ? 1 : first % 7;
  } catch {
    return 1;
  }
}

export const weekOf = (key: string) => addDays(key, -((dateOf(key).getDay() - weekStartsOn() + 7) % 7));

export const weekdayName = (key: string) => WEEKDAYS[dateOf(key).getDay()]!;
export const monthName = (key: string) => MONTHS[dateOf(key).getMonth()]!;
/** "June 15, 2025" */
export const longDate = (key: string) => `${monthName(key)} ${dateOf(key).getDate()}, ${dateOf(key).getFullYear()}`;
/** "Sunday 15 June" */
export const dayName = (key: string) => `${weekdayName(key)} ${dateOf(key).getDate()} ${monthName(key)}`;
/** "Sun 15 Jun" */
export const shortDate = (key: string) =>
  `${weekdayName(key).slice(0, 3)} ${dateOf(key).getDate()} ${monthName(key).slice(0, 3)}`;

export const dayStart = (key: string) => dateOf(key).getTime();
export const clock = (ms: number) => {
  const d = new Date(ms);
  return `${two(d.getHours())}:${two(d.getMinutes())}`;
};

let twelve: boolean | undefined;
/** "14:05", or "2:05 PM" where the browser's language writes it so. */
export function showTime(hhmm: string): string {
  twelve ??= new Intl.DateTimeFormat(undefined, { hour: "numeric" }).resolvedOptions().hour12 === true;
  if (!twelve) return hhmm;
  const [h = 0, m = 0] = hhmm.split(":").map(Number);
  return `${h % 12 || 12}${m ? `:${two(m)}` : ""} ${h < 12 ? "AM" : "PM"}`;
}
export const timeText = (ms: number) => showTime(clock(ms));

/** ISO 8601 with the offset the local zone has at that instant. */
export function isoLocal(ms: number): string {
  const d = new Date(ms);
  const off = -d.getTimezoneOffset();
  const a = Math.abs(off);
  return `${dayKey(d)}T${clock(ms)}:${two(d.getSeconds())}${off < 0 ? "-" : "+"}${two(Math.floor(a / 60))}:${two(a % 60)}`;
}

export const localZone = () => Intl.DateTimeFormat().resolvedOptions().timeZone;

/** The instant of a date and a clock time, local. */
export function instantOfClock(key: string, hhmm: string): number {
  const d = dateOf(key);
  const [h = 0, m = 0] = hhmm.split(":").map(Number);
  d.setHours(h, m, 0, 0);
  return d.getTime();
}

/** The wall clock of *zone* at *ms*, as if it were UTC: plain arithmetic, no clock changes. */
export function wallIn(ms: number, zone: string): number {
  let parts: Intl.DateTimeFormatPart[];
  try {
    parts = new Intl.DateTimeFormat("en-US", {
      timeZone: zone, hourCycle: "h23", year: "numeric", month: "2-digit", day: "2-digit",
      hour: "2-digit", minute: "2-digit", second: "2-digit",
    }).formatToParts(new Date(ms));
  } catch {
    return wallIn(ms, localZone());
  }
  const at = (type: string) => Number(parts.find((p) => p.type === type)?.value);
  return Date.UTC(at("year"), at("month") - 1, at("day"), at("hour"), at("minute"), at("second"));
}

/** The instant at which *zone*'s clock reads *wall* (see wallIn). */
export function instantIn(wall: number, zone: string): number {
  const offset = (ms: number) => wallIn(ms, zone) - ms;
  const guess = wall - offset(wall);
  return wall - offset(guess);
}

/* The hour rows of the grid. A day the clocks change has one hour less, or one twice. */

export interface HourRow {
  hour: number;
  /** 1 for the second time the clock reads that hour. */
  again: number;
}
const sameRow = (a: HourRow, b: HourRow) => a.hour === b.hour && a.again === b.again;
const before = (a: HourRow, b: HourRow) => a.hour - b.hour || a.again - b.again;

export function hoursOf(key: string): Array<HourRow & { ms: number }> {
  const out: Array<HourRow & { ms: number }> = [];
  const end = dayStart(addDays(key, 1));
  let last = -1;
  for (let ms = dayStart(key); ms < end; ms += HOUR) {
    const hour = new Date(ms).getHours();
    out.push({ hour, again: hour === last ? 1 : 0, ms });
    last = hour;
  }
  return out;
}

export function rowsFor(days: string[]): HourRow[] {
  const rows: HourRow[] = [];
  for (const day of days) {
    for (const { hour, again } of hoursOf(day)) {
      if (!rows.some((r) => sameRow(r, { hour, again }))) rows.push({ hour, again });
    }
  }
  return rows.sort(before);
}

export const hasRow = (day: string, row: HourRow) => hoursOf(day).some((h) => sameRow(h, row));

/** Where an instant lies on the grid of *day*, in rows from the top. */
export function rowPos(day: string, ms: number, rows: HourRow[]): number {
  const hours = hoursOf(day);
  if (!hours.length || ms <= hours[0]!.ms) return 0;
  if (ms >= dayStart(addDays(day, 1))) return rows.length;
  for (let i = hours.length - 1; i >= 0; i--) {
    const h = hours[i]!;
    if (ms >= h.ms) return rows.findIndex((r) => sameRow(r, h)) + Math.min(1, (ms - h.ms) / HOUR);
  }
  return 0;
}

export function instantAt(day: string, pos: number, rows: HourRow[]): number {
  const row = Math.floor(pos);
  if (row >= rows.length) return dayStart(addDays(day, 1));
  const wanted = rows[Math.max(0, row)]!;
  const hours = hoursOf(day);
  const same = hours.find((h) => sameRow(h, wanted));
  if (same) return same.ms + (row < 0 ? 0 : Math.round((pos - row) * HOUR));
  return hours.find((h) => before(wanted, h) < 0)?.ms ?? dayStart(addDays(day, 1));
}
