const DAY_NAMES: Record<string, string> = {
  "0": "Sunday",
  "1": "Monday",
  "2": "Tuesday",
  "3": "Wednesday",
  "4": "Thursday",
  "5": "Friday",
  "6": "Saturday",
  "7": "Sunday",
};

function pad2(n: number): string {
  return String(n).padStart(2, "0");
}

function parseTime(min: string, hour: string): string | null {
  if (!/^\d{1,2}$/.test(min) || !/^\d{1,2}$/.test(hour)) return null;
  const m = Number(min);
  const h = Number(hour);
  if (m < 0 || m > 59 || h < 0 || h > 23) return null;
  return `${pad2(h)}:${pad2(m)}`;
}

/** The time zone of this browser, by its IANA name. */
export function localZone(): string {
  return Intl.DateTimeFormat().resolvedOptions().timeZone || "UTC";
}

const plainZone = (zone: string) => (!zone || zone === "Etc/UTC" ? "UTC" : zone);

/** The zone a schedule counts in when it is not the one of this browser. Steps such as "every 5 minutes" need none. */
export function otherZone(schedule: string, timezone: string): string | null {
  const zone = plainZone(timezone);
  if (zone === plainZone(localZone())) return null;
  return /^Every (minute|hour|\d)/.test(describeSchedule(schedule) ?? "") ? null : zone;
}

export function describeSchedule(schedule: string): string | null {
  const parts = schedule.trim().split(/\s+/);
  if (parts.length !== 5) return null;
  const [min, hour, dom, month, dow] = parts as [string, string, string, string, string];
  if (month !== "*") return null;

  // Every N minutes: */N * * * *
  if (hour === "*" && dom === "*" && dow === "*" && /^\*\/\d+$/.test(min)) {
    const n = Number(min.slice(2));
    if (n < 1 || n >= 60 || 60 % n !== 0) return null; // 45 means minutes 0 and 45, not every 45
    return n === 1 ? "Every minute" : `Every ${n} minutes`;
  }

  // Every N hours at minute 0: 0 */N * * *
  if (dom === "*" && dow === "*" && /^\*\/\d+$/.test(hour) && min === "0") {
    const n = Number(hour.slice(2));
    if (n < 1 || n >= 24 || 24 % n !== 0) return null;
    return n === 1 ? "Every hour" : `Every ${n} hours`;
  }

  const time = parseTime(min, hour);
  if (!time) return null;

  // Every day at HH:MM
  if (dom === "*" && dow === "*") return `Every day at ${time}`;

  // Weekdays
  if (dom === "*" && dow === "1-5") return `On weekdays at ${time}`;

  // Specific single day of week
  if (dom === "*" && /^[0-7]$/.test(dow)) {
    const name = DAY_NAMES[dow];
    if (!name) return null;
    return `On ${name} at ${time}`;
  }

  // Day of month
  if (/^\d{1,2}$/.test(dom) && dow === "*") {
    const d = Number(dom);
    if (d < 1 || d > 31) return null;
    return `On day ${d} of every month at ${time}`;
  }

  return null;
}
