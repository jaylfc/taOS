export type CronPreset = {
  id: string;
  label: string;
  cron: string;
  kind: "hourly" | "daily" | "weekly" | "every15";
};

const DAY_NAMES = [
  "Sunday",
  "Monday",
  "Tuesday",
  "Wednesday",
  "Thursday",
  "Friday",
  "Saturday",
] as const;

const DAY_NAMES_SHORT = ["Sun", "Mon", "Tue", "Wed", "Thu", "Fri", "Sat"] as const;

export function cronPresets(): CronPreset[] {
  return [
    { id: "hourly", label: "Every hour", cron: "0 * * * *", kind: "hourly" },
    { id: "daily", label: "Daily at 3am", cron: "0 3 * * *", kind: "daily" },
    { id: "every15", label: "Every 15 min", cron: "*/15 * * * *", kind: "every15" },
    { id: "weekly", label: "Every week", cron: "0 9 * * 1", kind: "weekly" },
  ];
}

export function weeklyCron(dayOfWeek: number, hour: number, minute: number): string {
  const safeDay = Math.min(6, Math.max(0, Math.trunc(dayOfWeek)));
  const safeHour = Math.min(23, Math.max(0, Math.trunc(hour)));
  const safeMinute = Math.min(59, Math.max(0, Math.trunc(minute)));
  return `${safeMinute} ${safeHour} * * ${safeDay}`;
}

function pad2(n: number): string {
  return String(n).padStart(2, "0");
}

function formatTime(hour: number, minute: number): string {
  const h = ((hour % 24) + 24) % 24;
  const suffix = h >= 12 ? "PM" : "AM";
  const h12 = h % 12 === 0 ? 12 : h % 12;
  return `${h12}:${pad2(minute)} ${suffix}`;
}

function parseFieldToken(token: string): number | null {
  if (/^\d+$/.test(token)) return Number(token);
  return null;
}

export function describeCron(cronExpr: string | null | undefined): string {
  if (!cronExpr || !cronExpr.trim()) return "No schedule";
  const parts = cronExpr.trim().split(/\s+/);
  if (parts.length !== 5) return `${cronExpr} (UTC)`;
  const [minT, hourT, domT, monT, dowT] = parts as [string, string, string, string, string];

  if (minT === "0" && hourT === "*" && domT === "*" && monT === "*" && dowT === "*") {
    return "Every hour, on the hour (UTC)";
  }
  if (minT.startsWith("*/") && hourT === "*" && domT === "*" && monT === "*" && dowT === "*") {
    const n = parseFieldToken(minT.slice(2));
    if (n !== null) return `Every ${n} minutes (${cronExpr}, UTC)`;
  }

  const min = parseFieldToken(minT);
  const hour = parseFieldToken(hourT);

  if (min !== null && hour !== null && domT === "*" && monT === "*" && dowT === "*") {
    return `Every day at ${formatTime(hour, min)} (UTC)`;
  }

  if (min !== null && hour !== null && domT === "*" && monT === "*" && dowT !== "*") {
    const day = parseFieldToken(dowT);
    if (day !== null && day >= 0 && day <= 6) {
      return `Every week on ${DAY_NAMES[day]} at ${formatTime(hour, min)} (UTC)`;
    }
    return `Every week on ${dowT} at ${formatTime(hour, min)} (UTC)`;
  }

  return `Custom schedule: ${cronExpr} (UTC)`;
}

export type WeeklyDraft = {
  dayOfWeek: number;
  hour: number;
  minute: number;
};

export function parseWeeklyCron(cronExpr: string | null | undefined): WeeklyDraft | null {
  if (!cronExpr) return null;
  const parts = cronExpr.trim().split(/\s+/);
  if (parts.length !== 5) return null;
  const [minT, hourT, domT, monT, dowT] = parts as [string, string, string, string, string];
  const min = parseFieldToken(minT);
  const hour = parseFieldToken(hourT);
  const day = parseFieldToken(dowT);
  if (min === null || hour === null || day === null) return null;
  if (domT !== "*" || monT !== "*") return null;
  if (day < 0 || day > 6) return null;
  return { dayOfWeek: day, hour, minute: min };
}

export function dayOptions(): { value: number; label: string }[] {
  return DAY_NAMES.map((name, value) => ({ value, label: name }));
}

export function formatNextRunLocal(nextFire: number | null): string {
  if (!nextFire) return "No next run scheduled";
  const date = new Date(nextFire * 1000);
  if (Number.isNaN(date.getTime())) return "No next run scheduled";
  const now = Date.now();
  const diff = date.getTime() - now;
  const abs = new Intl.DateTimeFormat(undefined, {
    weekday: "short",
    month: "short",
    day: "numeric",
    hour: "numeric",
    minute: "2-digit",
    timeZoneName: "short",
  }).format(date);
  if (diff <= 0) return `Due now (${abs})`;
  const mins = Math.round(diff / 60_000);
  if (mins < 60) return `In ${mins} min (${abs})`;
  const hrs = Math.round(mins / 60);
  if (hrs < 24) return `In ${hrs} hr (${abs})`;
  const days = Math.round(hrs / 24);
  return `In ${days} day${days === 1 ? "" : "s"} (${abs})`;
}

export function formatLastFired(nextFireOrLast: number | null): string {
  if (!nextFireOrLast) return "never";
  const diff = Math.max(0, Date.now() - nextFireOrLast * 1000);
  const mins = Math.floor(diff / 60_000);
  if (mins < 1) return "just now";
  if (mins < 60) return `${mins}m ago`;
  const hrs = Math.floor(mins / 60);
  if (hrs < 24) return `${hrs}h ago`;
  return `${Math.floor(hrs / 24)}d ago`;
}

export function shortDayName(day: number): string {
  return DAY_NAMES_SHORT[day] ?? String(day);
}

export function toTimeInputValue(hour: number, minute: number): string {
  return `${pad2(hour)}:${pad2(minute)}`;
}

export function parseTimeInputValue(value: string): { hour: number; minute: number } | null {
  const m = /^(\d{1,2}):(\d{2})$/.exec(value.trim());
  if (!m) return null;
  const hour = Number(m[1]);
  const minute = Number(m[2]);
  if (hour < 0 || hour > 23 || minute < 0 || minute > 59) return null;
  return { hour, minute };
}
