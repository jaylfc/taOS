import {
  Calendar, FileText, History, Inbox, Link, Search, type LucideIcon,
} from "lucide-react";
import type { Tone } from "@/components/look";
import { sayWhy } from "./api";
import type { MemoryData } from "./use-memory-data";
import type { Page } from "./types";
import { addDays, count, dayName, isDay, plural, today } from "./words";

export interface Figure {
  id: string; label: string; value: string; note: string; icon: LucideIcon; tone: Tone;
}
export interface Attention {
  id: string; title: string; detail: string; page: Page; tone: "warning" | "danger";
}
export type Verdict = "loading" | "limited" | "unknown" | "attention" | "ok";

const UNKNOWN = "Not known";

/** A number the controller did not send is not known, never 0. */
const number = (v: unknown) => (typeof v === "number" ? count(v) : UNKNOWN);

/** The controller keeps the sessions to administrators, and this is not one. */
export const sessionsShut = (data: MemoryData, admin: boolean) => !admin && data.sessionsRefused;

export function overview(data: MemoryData, admin: boolean) {
  const { stats, catalog, endpoint } = data;
  const s = stats.data, c = catalog.data;
  const shut = sessionsShut(data, admin);
  const archive = s?.archive, kg = s?.kg;
  const now = today();
  const sorted = isDay(c?.last_split_date) ? c.last_split_date : null;
  // only the controller saying null means never; a date not sent is not known
  const never = c?.last_split_date === null;

  const figures: Figure[] = [];
  if (admin) {
    const mb = archive?.disk_usage_mb;
    figures.push({ id: "events", label: "Events kept", value: number(archive?.total_events),
      note: typeof mb === "number" ? `${mb.toFixed(1)} MB on disk` : "Everything said and done", icon: Inbox, tone: "blue" });
  }
  const days = c?.days_cataloged;
  if (!shut) {
    figures.push({ id: "sessions", label: "Sessions", value: number(c?.total_sessions),
      note: typeof days === "number" ? `from ${plural(days, "day", "days")}` : "Sorted conversations",
      icon: Calendar, tone: "purple" });
    figures.push({ id: "sorted", label: "Last sorted day", value: sorted ? dayName(sorted, now) : never ? "Never" : UNKNOWN,
      note: "Days are counted in UTC", icon: History, tone: "teal" });
  }
  if (admin) {
    const things = kg?.entities;
    const present = (v: unknown) => (!s ? UNKNOWN : v ? "Present" : "Not reported");
    const filled = (v?: object) => (v && Object.keys(v).length ? v : undefined);
    figures.push({ id: "facts", label: "Facts it knows", value: number(kg?.triples),
      note: typeof things === "number" ? `about ${plural(things, "thing", "things")}` : "Connected facts",
      icon: Link, tone: "orange" });
    figures.push({ id: "index", label: "Search index", value: present(filled(s?.vector)), note: "Finds by meaning",
      icon: Search, tone: "grey" });
    figures.push({ id: "summaries", label: "Session summaries", value: present(filled(s?.crystals)),
      note: "Short stories of sessions", icon: FileText, tone: "grey" });
  }

  const attention: Attention[] = [];
  const add = (id: string, title: string, detail: string, page: Page, tone: Attention["tone"] = "warning") =>
    attention.push({ id, title, detail, page, tone });
  if (admin) {
    if (endpoint.data && !endpoint.data.reachable) {
      add("service", "The memory service is not answering", "Nothing new can be remembered or searched until it does.",
        "settings", "danger");
    } else if (endpoint.error) {
      add("service", "Whether the memory service answers is not known", sayWhy(endpoint.error), "settings");
    }
    if (stats.error) {
      add("stats", "The numbers could not be read", s ? "These are the last ones that could." : sayWhy(stats.error),
        "overview");
    }
  }
  if (catalog.error && !shut) add("catalog", "The sessions could not be counted", sayWhy(catalog.error), "sessions");
  const newest = archive?.newest_event;
  const newestDay = newest && newest > 0 ? new Date(newest * 1000).toISOString().slice(0, 10) : "";
  if (admin && data.has("pipeline") && (archive?.total_events ?? 0) > 0) {
    if (never) {
      add("unsorted", "Nothing has been sorted into sessions yet", "Events are kept. Sort them to search and read them by day.", "how");
    } else if (sorted && sorted < addDays(now, -1) && newestDay > sorted) {
      add("behind", "Some days are waiting to be sorted", `The last sorted day is ${dayName(sorted, now)}.`, "how");
    }
  }

  const asked = (r: { data?: unknown; error?: unknown }) => r.data !== undefined || r.error !== undefined;
  let verdict: Verdict, headline: string, line = "";
  if (!asked(catalog) || (admin && !(asked(stats) && asked(endpoint)))) {
    verdict = "loading";
    headline = "Looking...";
  } else if (!admin) {
    verdict = "limited";
    headline = shut ? "Only an administrator sees the sessions" : "You can read the sessions";
    line = shut ? "Agents shows what is kept for you." : "Only an administrator sees how the memory service is doing.";
  } else if (!s && !c) {
    verdict = "unknown";
    headline = "Memory could not be asked";
    line = "Nothing here says whether it works.";
  } else if (attention.length) {
    verdict = "attention";
    headline = "Needs attention";
    line = attention.length === 1 ? "One thing to look at." : `${attention.length} things to look at.`;
  } else {
    verdict = "ok";
    headline = "Memory is working";
    const events = archive?.total_events, total = c?.total_sessions;
    line = (events ?? 0) > 0 || (total ?? 0) > 0 ? "The service answers and there is nothing to do."
      : events === 0 && total === 0 ? "Nothing is kept yet. It fills as you and your agents talk and work."
      : "The service answers. How much is kept is not known.";
  }
  return { verdict, headline, line, figures, attention };
}

/** Where the service is, by name; an address is never shown. */
export function serviceWhere(url: string | undefined, local: boolean | undefined): string {
  if (local) return "On this controller";
  let host = "";
  try {
    host = new URL(url ?? "").hostname;
  } catch { /* stays unnamed */ }
  const address = /^[\d.]+$/.test(host) || host.startsWith("[") || host.includes(":");
  return host && !address ? `On ${host}` : "On another computer";
}
