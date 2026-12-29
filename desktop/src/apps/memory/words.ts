import type { Session } from "./types";

export const count = (n: number) => n.toLocaleString("en-GB");
export const plural = (n: number, one: string, many: string) => `${count(n)} ${n === 1 ? one : many}`;
export const title = (key: string) => {
  const t = key.replace(/_/g, " ");
  return t.charAt(0).toUpperCase() + t.slice(1);
};

// ---- days, all counted in UTC as the controller does ------------------------

export const today = () => new Date().toISOString().slice(0, 10);

export function addDays(day: string, n: number): string {
  const d = new Date(`${day}T12:00:00Z`);
  d.setUTCDate(d.getUTCDate() + n);
  return d.toISOString().slice(0, 10);
}

export const isDay = (text: unknown): text is string =>
  typeof text === "string" && /^\d{4}-\d{2}-\d{2}$/.test(text) && !Number.isNaN(Date.parse(`${text}T12:00:00Z`));

export function formatDay(day: string, options: Intl.DateTimeFormatOptions): string {
  return new Intl.DateTimeFormat("en-GB", { timeZone: "UTC", ...options }).format(new Date(`${day}T12:00:00Z`));
}

/** Today, Yesterday, Sunday 27 December, or 3 March 2025. */
export function dayName(day: unknown, now = today()): string {
  if (!isDay(day)) return "";
  if (day === now) return "Today";
  if (day === addDays(now, -1)) return "Yesterday";
  const near = day.slice(0, 4) === now.slice(0, 4);
  return formatDay(day, near
    ? { weekday: "long", day: "numeric", month: "long" }
    : { day: "numeric", month: "long", year: "numeric" }).replace(",", "");
}

export function span(s: Session): string {
  const a = s.start_str ?? "", b = s.end_str ?? "";
  if (!a) return b ? `${b} UTC` : "";
  return `${b ? `${a} to ${b}` : a} UTC`;
}

export const clock = (seconds: unknown) =>
  typeof seconds === "number" && seconds > 0 ? new Date(seconds * 1000).toISOString().slice(11, 16) : "";

/** A time written for a machine, in words; empty when it is not that simple. */
export function cron(line: string): string {
  const f = line.trim().split(/\s+/);
  if (f.length !== 5 || f[2] !== "*" || f[3] !== "*") return "";
  const [m = "", h = "", , , w = ""] = f;
  const whole = (t: string, max: number) => /^\d+$/.test(t) && Number(t) <= max;
  if (!whole(m, 59)) return "";
  if (h === "*" && w === "*") return Number(m) === 0 ? "Every hour" : `Every hour at minute ${Number(m)}`;
  if (!whole(h, 23)) return "";
  const at = `${h.padStart(2, "0")}:${m.padStart(2, "0")}`;
  if (w === "*") return `Every day at ${at}`;
  if (!whole(w, 7)) return "";
  const names = ["Sunday", "Monday", "Tuesday", "Wednesday", "Thursday", "Friday", "Saturday", "Sunday"];
  return `Every ${names[Number(w)]} at ${at}`;
}

export const secretKey = (key: string) =>
  /(token|secret|password|passphrase|api_?key|_key|^key)$/i.test(key);

// ---- words people said -------------------------------------------------------

const WHOLE = new RegExp(
  "-----BEGIN [A-Z ]*PRIVATE KEY-----[\\s\\S]*?(-----END [A-Z ]*-----|$)"
  + "|\\b(?:sk|rk|pk)-[A-Za-z0-9_\\-]{8,}|\\bgh[pousr]_[A-Za-z0-9]{16,}|\\bgithub_pat_[A-Za-z0-9_]{20,}"
  + "|\\bxox[abprs]-[A-Za-z0-9\\-]{10,}|\\bAKIA[0-9A-Z]{16}\\b"
  + "|\\beyJ[A-Za-z0-9_\\-]{8,}\\.[A-Za-z0-9_\\-]{8,}\\.[A-Za-z0-9_\\-]{4,}"
  + "|(?<=[Bb]earer )[A-Za-z0-9._\\-]{12,}", "g");
// A secret's name, also at the end of a longer one (db_password, clientSecret), then what joins
// it to its value. The name may be quoted, also inside text quoted once more (\").
const NAME = /(?:password|passwd|passphrase|secret|token|api[_ -]?key)/;
const JOIN = /(?:(?:\\*["'`])?\]?\s*(?::=|=>|[:=])\s*|\s+is\s+)(?:[rbuf]{1,2}(?=["']))?/;
/** A quoted value goes whole, spaces too, up to the same quote, or to the end of
 *  the line when it never closes. A bare one ends at a space or a mark. */
const VALUE = [
  /(\\+["'])(?:(?!(?<!\\)\2)[^\r\n])+((?<!\\)\2)?/, // quoted once more: 2 opens, 3 closes
  /(")(?:\\.|[^"\\\r\n])+\\?("?)/, // 4 and 5
  /(')(?:\\.|[^'\\\r\n])+\\?('?)/, // 6 and 7
  /(`)(?:\\.|[^`\\\r\n])+\\?(`?)/, // 8 and 9
  /[^\s",;]{4,}/,
];
const NAMED = new RegExp(`(${NAME.source}${JOIN.source})(?:${VALUE.map((v) => v.source).join("|")})`, "gi");
const hide = (_all: string, head: string, ...q: (string | undefined)[]) => {
  const open = q[0] ?? q[2] ?? q[4] ?? q[6] ?? "";
  const close = q[1] ?? q[3] ?? q[5] ?? q[7] ?? "";
  return `${head}${open}[hidden]${close}`;
};
const IN_URL = /(:\/\/)[^/\s:@]{1,256}:[^/\s@]{1,256}@/g;

const TEXT_LIMIT = 4000;

/** Secrets the archive did not take out are hidden, as the native app does, and
 *  one very long text is cut before it is searched. */
export function shown(value: unknown, limit = TEXT_LIMIT): string {
  if (typeof value !== "string") return "";
  const text = value.slice(0, limit * 2)
    .replace(WHOLE, "[hidden]")
    .replace(NAMED, hide)
    .replace(IN_URL, "$1");
  return text.length > limit || value.length > limit * 2 ? `${text.slice(0, limit)}...` : text;
}
