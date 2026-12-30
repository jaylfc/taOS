import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { api, CalError, saying } from "./api";
import { CALENDAR_CHANGED } from "./changed";
import { agendaDay, isoDay, keyOf, rangeFor, shownEvents, stepBy } from "./model";
import { addDays, addMonths, dayKey } from "./time";
import type { Calendar, CalEvent, View } from "./types";

/** Which calendars are switched off is remembered in this browser, as the native app does. */
const HIDDEN_KEY = "taos.calendar.hidden";
const RETRY_MS = 10_000;

export type Status = "loading" | "ready" | "away" | "refused";

interface Loaded {
  /** Which days these are the events of. */
  range: string;
  calendars: Calendar[];
  events: CalEvent[];
  extra: CalEvent[];
}
const NOTHING: Loaded = { range: "", calendars: [], events: [], extra: [] };

function storedHidden(): Set<string> {
  try {
    const ids = JSON.parse(localStorage.getItem(HIDDEN_KEY) ?? "[]");
    return new Set(Array.isArray(ids) ? ids : []);
  } catch {
    return new Set();
  }
}

export function useCalendarData(compact: boolean) {
  const [today, setToday] = useState(() => dayKey(new Date()));
  const [now, setNow] = useState(() => Date.now());
  const [chosenView, setView] = useState<View>("week");
  const [anchor, setAnchor] = useState(today);
  const [selected, setSelected] = useState(today);
  const [hidden, setHidden] = useState(storedHidden);
  const [loaded, setLoaded] = useState<Loaded | null>(null);
  const [status, setStatus] = useState<Status>("loading");
  const [problem, setProblem] = useState("");
  const view: View = compact ? "week" : chosenView; // the phone has the week strip and a day list

  const [first, after] = rangeFor(view, anchor);
  // the side list's day (tomorrow, or the chosen one) may lie outside the shown range
  const agenda = agendaDay(selected, today, compact);
  const extra = agenda < first || agenda >= after ? agenda : "";

  const asked = useRef(0);
  const load = useCallback(async () => {
    const mine = ++asked.current;
    try {
      const [calendars, events, more] = await Promise.all([
        api.calendars(),
        api.events(isoDay(first), isoDay(after)),
        extra ? api.events(isoDay(extra), isoDay(addDays(extra, 1))) : Promise.resolve([]),
      ]);
      if (mine !== asked.current) return; // a later question is on its way
      setLoaded({ range: `${first} ${after} ${extra}`, calendars, events, extra: more });
      setStatus("ready");
      setProblem("");
    } catch (e) {
      if (mine !== asked.current) return;
      const refused = e instanceof CalError && e.why === "refused";
      if (refused) setLoaded(null);
      setStatus(refused ? "refused" : "away");
      setProblem(saying(e));
    }
  }, [first, after, extra]);

  useEffect(() => {
    void load();
  }, [load]);
  useEffect(() => () => void asked.current++, []);

  useEffect(() => {
    const again = () => void load();
    window.addEventListener(CALENDAR_CHANGED, again);
    return () => window.removeEventListener(CALENDAR_CHANGED, again);
  }, [load]);

  useEffect(() => {
    if (status !== "away") return;
    const timer = setInterval(() => void load(), RETRY_MS);
    return () => clearInterval(timer);
  }, [status, load]);

  // the now line, and the day turning over
  useEffect(() => {
    const timer = setInterval(() => {
      setNow(Date.now());
      const day = dayKey(new Date());
      if (day === today) return;
      setAnchor((a) => (a === today ? day : a));
      setSelected((s) => (s === today ? day : s));
      setToday(day);
    }, 60_000);
    return () => clearInterval(timer);
  }, [today]);

  const data = loaded ?? NOTHING;
  const events = useMemo(() => shownEvents([data.events, data.extra], hidden), [data, hidden]);
  const eventFor = useCallback(
    (key: string) => [...data.events, ...data.extra].find((e) => keyOf(e) === key),
    [data],
  );

  return {
    today, now, view, anchor, selected, agenda, status, problem, events, eventFor, hidden,
    calendars: data.calendars,
    loaded: loaded !== null,
    /** The days now on screen are the ones that were answered. */
    current: data.range === `${first} ${after} ${extra}`,
    refresh: load,
    setView(next: View) {
      // the day view opens on the day that was picked
      if (next === "day" && selected >= first && selected < after) setAnchor(selected);
      setView(next);
    },
    select(day: string) {
      setSelected(day);
      if (day < first || day >= after || view === "day") setAnchor(day);
    },
    step(n: number) {
      const next = stepBy(view, anchor, n);
      setAnchor(next);
      setSelected(view === "week" ? addDays(selected, 7 * n) : next);
    },
    /** The small month's own arrows: another month, whatever the view shows. */
    stepMonth(n: number) {
      const next = addMonths(anchor, n);
      setAnchor(next);
      setSelected(next);
    },
    goToday() {
      setAnchor(today);
      setSelected(today);
    },
    openDay(day: string) {
      setSelected(day);
      setAnchor(day);
      setView("day");
    },
    setShown(id: string, shown: boolean) {
      const next = new Set(hidden);
      if (shown) next.delete(id);
      else next.add(id);
      setHidden(next);
      try {
        localStorage.setItem(HIDDEN_KEY, JSON.stringify([...next]));
      } catch {
        /* private mode: the switch still holds while the window is open */
      }
    },
  };
}

export type CalendarData = ReturnType<typeof useCalendarData>;
