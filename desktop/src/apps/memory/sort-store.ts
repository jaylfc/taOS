import { create } from "zustand";
import { call, unsure, whyOf } from "./api";
import { addDays, plural, today } from "./words";

export interface Run {
  id: number;
  title: string;
  state: "running" | "done" | "failed" | "unsure";
  detail: string;
  at: string;
}

interface Sorting {
  /** Whose runs these are. */
  owner: string;
  runs: Run[];
  running: boolean;
  finished: number;
}

/** Kept outside the window: a sort goes on when its window is closed, and a
 *  second one must not start over it. */
export const useSorting = create<Sorting>(() => ({ owner: "", runs: [], running: false, finished: 0 }));

let next = 0;

export function openSorting(owner: string) {
  const s = useSorting.getState();
  if (s.owner !== owner) useSorting.setState({ owner, runs: [], running: false });
  else if (!s.running) useSorting.setState({ runs: [] });
}

interface Day {
  split?: { sessions_created?: number; skipped?: boolean; error?: string };
  enrich?: { model?: string; errors?: unknown[] };
  crystallize?: { errors?: unknown[]; skipped?: boolean; reason?: string };
}

/** What the answer says happened, step by step. */
function sum(answer: unknown): Pick<Run, "state" | "detail"> {
  const list = (Array.isArray(answer) ? answer : [answer]) as Day[];
  const days = list.filter((d) => d && (d.split || d.enrich || d.crystallize));
  let sessions = 0, empty = 0, kept = 0, failed = 0, model = "", skipped = "";
  for (const d of days) {
    const error = d.split?.error ?? "";
    sessions += d.split?.sessions_created ?? 0;
    kept += d.split?.skipped ? 1 : 0;
    if (error === "no archive file" || error === "empty archive") empty += 1;
    else if (error || d.enrich?.errors?.length || d.crystallize?.errors?.length) failed += 1;
    model ||= d.enrich?.model ?? "";
    if (d.crystallize?.skipped) skipped ||= d.crystallize.reason ?? "skipped";
  }
  // an answer that names no day is not a day sorted
  if (!days.length) return { state: "failed", detail: "The controller reported no day." };
  const words = [plural(days.length, "day", "days"), plural(sessions, "session", "sessions")];
  if (kept) words.push(`${kept} already sorted, not cut again`);
  if (empty) words.push(`${empty} with nothing kept`);
  if (failed) words.push(`${failed} with a failed step`);
  let detail = `${words.join(", ")}.`;
  if (model) detail += ` Titles by ${model}.`;
  if (skipped) {
    detail += skipped === "tier < 2" ? " No summaries: this controller is too small for them." : " Summaries were skipped.";
  }
  return { state: failed ? "failed" : "done", detail };
}

async function run(title: string, url: string, body?: object) {
  // the guard is taken before anything is awaited
  if (useSorting.getState().running) return;
  const id = ++next;
  const at = new Date().toTimeString().slice(0, 5);
  useSorting.setState((s) => ({
    running: true,
    runs: [{ id, title, at, state: "running" as const, detail: "This can take some minutes." }, ...s.runs].slice(0, 20),
  }));
  let end: Pick<Run, "state" | "detail">;
  try {
    end = sum(await call<unknown>(url, "POST", body));
  } catch (e) {
    end = whyOf(e) === "refused"
      ? { state: "failed", detail: "Only an administrator can sort." }
      : unsure(e)
        ? { state: "unsure", detail: "No answer yet. The controller may still be sorting; look at the sessions later." }
        : { state: "failed", detail: "The controller did not accept this." };
  }
  // only the run still listed may end it: after another sign-in, and back again,
  // the same account can have a newer run going
  if (!useSorting.getState().runs.some((r) => r.id === id)) return;
  useSorting.setState((s) => ({
    running: false,
    finished: s.finished + 1,
    runs: s.runs.map((r) => (r.id === id ? { ...r, ...end } : r)),
  }));
}

export const sortDay = (day: string) => run(`Sort ${day}`, "/api/memory/catalog/index", { date: day });
export const sortYesterday = () => sortDay(addDays(today(), -1));

/** A range is always sent with both ends: the controller sorts only yesterday
 *  for anything else. An open end is today. */
export function sortRange(from: string, to: string) {
  const end = to || today();
  return run(`Sort ${from} to ${end}`, "/api/memory/catalog/index", { start_date: from, end_date: end });
}

export const rebuild = () => run("Rebuild every day", "/api/memory/catalog/rebuild");
