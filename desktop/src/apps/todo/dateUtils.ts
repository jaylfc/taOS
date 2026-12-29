export function relativeTime(ts: number): string {
  const diff = Date.now() - ts * 1000;
  const mins = Math.floor(diff / 60_000);
  if (mins < 1) return "just now";
  if (mins < 60) return `${mins}m ago`;
  const hrs = Math.floor(mins / 60);
  if (hrs < 24) return `${hrs}h ago`;
  const days = Math.floor(hrs / 24);
  return `${days}d ago`;
}

export function formatDueDate(ts: number): string {
  const d = new Date(ts * 1000);
  const now = new Date();
  const isToday =
    d.getFullYear() === now.getFullYear() &&
    d.getMonth() === now.getMonth() &&
    d.getDate() === now.getDate();
  const tomorrow = new Date(now);
  tomorrow.setDate(tomorrow.getDate() + 1);
  const isTomorrow =
    d.getFullYear() === tomorrow.getFullYear() &&
    d.getMonth() === tomorrow.getMonth() &&
    d.getDate() === tomorrow.getDate();

  const time = d.toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" });
  if (isToday) return `Today ${time}`;
  if (isTomorrow) return `Tomorrow ${time}`;
  return d.toLocaleDateString([], {
    month: "short",
    day: "numeric",
    hour: "2-digit",
    minute: "2-digit",
  });
}

export function isOverdue(ts: number): boolean {
  return ts * 1000 < Date.now();
}

function pad2(n: number): string {
  return String(n).padStart(2, "0");
}

/** Convert unix seconds to a local `YYYY-MM-DDTHH:MM` value for datetime-local inputs. */
export function timestampToLocalInput(ts: number | null): string {
  if (ts === null || !Number.isFinite(ts)) return "";
  const d = new Date(ts * 1000);
  return `${d.getFullYear()}-${pad2(d.getMonth() + 1)}-${pad2(d.getDate())}T${pad2(d.getHours())}:${pad2(d.getMinutes())}`;
}

const LOCAL_DT_RE = /^(\d{4})-(\d{2})-(\d{2})T(\d{2}):(\d{2})(?::(\d{2}))?$/;

/** Convert a `YYYY-MM-DDTHH:MM` datetime-local value into ISO-8601 with explicit local timezone offset.
 *  Returns null if the wall time does not exist on that date (e.g. DST spring-forward gap or invalid date). */
export function localInputToIsoOffset(value: string): string | null {
  const trimmed = value.trim();
  const m = LOCAL_DT_RE.exec(trimmed);
  if (!m) return null;
  const y = Number(m[1]);
  const mo = Number(m[2]);
  const day = Number(m[3]);
  const hr = Number(m[4]);
  const min = Number(m[5]);
  const sec = m[6] ? Number(m[6]) : 0;
  const d = new Date(y, mo - 1, day, hr, min, sec);
  if (
    Number.isNaN(d.getTime()) ||
    d.getFullYear() !== y ||
    d.getMonth() + 1 !== mo ||
    d.getDate() !== day ||
    d.getHours() !== hr ||
    d.getMinutes() !== min
  ) {
    return null;
  }
  const offsetMins = -d.getTimezoneOffset();
  const sign = offsetMins >= 0 ? "+" : "-";
  const absMins = Math.abs(offsetMins);
  const offH = pad2(Math.floor(absMins / 60));
  const offM = pad2(absMins % 60);
  return `${d.getFullYear()}-${pad2(d.getMonth() + 1)}-${pad2(d.getDate())}T${pad2(d.getHours())}:${pad2(d.getMinutes())}:${pad2(d.getSeconds())}${sign}${offH}:${offM}`;
}
