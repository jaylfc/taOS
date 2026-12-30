import { useEffect, useRef, useState } from "react";
import { CalError, saying } from "./api";
import { changedFields, currentForm, retimed, run, takeBack, type Change, type Scope, type Undo } from "./changes";
import { create, type Draft } from "./create";
import { formFor, merged, timesOf, withValue } from "./form";
import { firstDayOf, keyOf, repeats } from "./model";
import { addDays, clock, dayStart, instantAt, instantIn, localZone, rowPos, rowsFor, wallIn } from "./time";
import type { CalEvent, FormValues } from "./types";

const NOTICE_MS = 8_000;
const HOUR_QUARTER = 900_000;

export interface Notice {
  text: string;
  warning?: boolean;
  undo?: boolean;
}
export interface Question {
  change: Change;
  /** One occurrence has no repeat rule or calendar of its own. */
  onlyAll: boolean;
  form?: Editing;
}
export interface Editing {
  values: FormValues;
  original: FormValues;
  draft: Draft;
  problem: string;
}

interface Source {
  eventFor: (key: string) => CalEvent | undefined;
  refresh: () => unknown;
}

export function useCalendarWrites({ eventFor, refresh }: Source) {
  const [saving, setSaving] = useState(false);
  const [question, setQuestion] = useState<Question | null>(null);
  const [editing, setEditing] = useState<Editing | null>(null);
  const [notice, setNotice] = useState<Notice | null>(null);
  /** The key the open details follow to, after a changed occurrence got its own row. */
  const [moved, setMoved] = useState<{ from: string; to: string } | null>(null);
  const [undos, setUndos] = useState<Undo[]>([]);
  const busy = useRef(false);

  useEffect(() => {
    if (!notice) return;
    const timer = setTimeout(() => setNotice(null), NOTICE_MS);
    return () => clearTimeout(timer);
  }, [notice]);

  const lock = (on: boolean) => {
    busy.current = on;
    setSaving(on);
  };
  const push = (u: Undo) => setUndos((list) => [...list, u].slice(-20));

  const perform = async (change: Change, scope: Scope, form?: Editing) => {
    if (busy.current) return;
    lock(true);
    const { title } = change.event;
    try {
      const { event, undo } = await run(change, scope);
      push(undo);
      const verb = change.kind === "delete" ? "Deleted" : change.kind === "patch" ? "Saved" : "Moved";
      setNotice({ text: `${verb} "${title}".`, undo: true });
      setMoved({ from: keyOf(change.event), to: change.kind === "delete" ? "" : keyOf(event) });
      if (form) setEditing(null);
    } catch (e) {
      const why = e instanceof CalError ? e.why : "failed";
      const text = why === "conflict" ? `Someone else changed "${title}" first. This is how it is now.`
        : why === "gone" ? `"${title}" is no longer there.`
          : `Not saved: ${saying(e)}`;
      if (!form) setNotice({ text, warning: true });
      else if (why === "gone") {
        setEditing({
          ...form, values: { ...form.values, key: "" },
          problem: "This event was deleted elsewhere. Your text is still here; Save makes it again.",
        });
      } else if (why === "conflict") {
        const current = await currentForm(change).catch(() => null);
        setEditing(current
          ? { ...form, values: merged(form.values, form.original, current), original: { ...current, key: form.values.key }, problem: text }
          : { ...form, problem: text });
      } else setEditing({ ...form, problem: text });
    } finally {
      lock(false);
      void refresh();
    }
  };

  const submit = (change: Change, form?: Editing) => {
    if (busy.current) return;
    if (repeats(change.event)) {
      const onlyAll = "rrule" in change.fields || "calendar_id" in change.fields;
      setQuestion({ change, onlyAll, form });
    } else void perform(change, "one", form);
  };

  const base = (e: CalEvent, kind: Change["kind"]): Change => ({ kind, event: e, fields: {}, version: e.version });

  const store = async (form: Editing) => {
    if (busy.current) return;
    lock(true);
    try {
      const { event, undo } = await create(form.values, form.draft);
      push(undo);
      setNotice({ text: `Added "${event.title}".`, undo: true });
      setEditing(null);
    } catch (e) {
      setEditing({ ...form, problem: saying(e) });
    } finally {
      lock(false);
      void refresh();
    }
  };

  return {
    saving, question, editing, notice, moved,
    canUndo: undos.length > 0,
    dismissNotice: () => setNotice(null),

    begin(values: FormValues, draft: Draft) {
      setEditing({ values, original: values, draft, problem: "" });
    },
    close: () => setEditing(null),
    change<K extends keyof FormValues>(field: K, value: FormValues[K]) {
      setEditing((now) => now && { ...now, values: withValue(now.values, field, value), problem: "" });
    },
    save() {
      if (!editing) return;
      const { values: f, original } = editing;
      const fail = (problem: string) => setEditing({ ...editing, problem });
      if (!f.title.trim()) return fail("Give the event a title.");
      const retime = !f.key || retimed(f, original);
      const when = retime ? timesOf(f) : {};
      if (typeof when === "string") return fail(when);
      if (!f.key) return void store(editing);
      const event = eventFor(f.key);
      if (!event) return fail("This event is no longer there. Your text is still here.");
      const fields = changedFields(f, original, event);
      if (retime) fields.all_day = f.allDay;
      if (!Object.keys(fields).length) return setEditing(null);
      submit({ ...base(event, "patch"), ...when, fields, version: f.version }, editing);
    },

    /** Days across and hour rows down, as a drag or the arrow keys give them. */
    moveBy(key: string, days: number, rows: number, columns: string[]) {
      const e = eventFor(key);
      if (!e || (!days && !rows)) return;
      if (e.all_day) {
        if (days) submit({ ...base(e, "move"), startDate: addDays(e.start, days), endDate: addDays(e.end, days) });
        return;
      }
      const start = Date.parse(e.start);
      const day = firstDayOf(e);
      let to: number;
      if (!rows) { // another day, the same time on the clock
        const zone = localZone();
        to = instantIn(wallIn(start, zone) + days * 86_400_000, zone);
      } else {
        const grid = rowsFor(columns.includes(day) ? columns : [day]);
        const pos = Math.round((rowPos(day, start, grid) + rows) * 4) / 4;
        to = instantAt(addDays(day, days), Math.max(0, Math.min(grid.length - 0.25, pos)), grid);
      }
      if (to !== start) submit({ ...base(e, "move"), start: to, end: to + Date.parse(e.end) - start });
    },

    resizeBy(key: string, rows: number) {
      const e = eventFor(key);
      if (!e || !rows || e.all_day) return;
      const start = Date.parse(e.start);
      const end = Date.parse(e.end);
      const day = clock(end) === "00:00" && end > start ? addDays(firstDayOf({ ...e, start: e.end }), -1) : firstDayOf({ ...e, start: e.end });
      const grid = rowsFor([day]);
      const at = end >= dayStart(addDays(day, 1)) ? grid.length : rowPos(day, end, grid);
      const pos = Math.round((at + rows) * 4) / 4;
      const to = Math.max(instantAt(day, Math.max(0, Math.min(grid.length, pos)), grid), start + HOUR_QUARTER);
      if (to !== end) submit({ ...base(e, "move"), start, end: to });
    },

    nextWeek(key: string) {
      const e = eventFor(key);
      if (e) submit(base(e, "next"));
    },
    remove(key: string) {
      const e = eventFor(key);
      if (e) submit(base(e, "delete"));
    },

    /** The details' own date and time. A new date takes the end with it. A problem in words, or "". */
    reschedule(key: string, when: { date: string; start: string; end: string; version: number }): string {
      const e = eventFor(key);
      if (!e) return "This event is no longer there.";
      const before = formFor(e);
      const now = { ...withValue(before, "date", when.date), start: when.start, end: when.end };
      const times = timesOf(now);
      if (typeof times === "string") return times;
      if (retimed(now, before)) submit({ ...base(e, "move"), ...times, version: when.version });
      return "";
    },

    answer(scope: Scope) {
      if (!question) return;
      setQuestion(null);
      void perform(question.change, scope, question.form);
    },
    cancelQuestion: () => setQuestion(null),

    async undo() {
      const last = undos.at(-1);
      if (!last || busy.current) return;
      lock(true);
      setUndos((list) => list.slice(0, -1));
      try {
        const answer = await takeBack(last);
        // our own undo moved the version on: the change before it now expects this one
        setUndos((list) => list.map((u) =>
          u.id === last.id && u.body.version === last.base ? { ...u, body: { ...u.body, version: answer.version } } : u));
        setNotice({ text: `Undone: "${last.title}".` });
      } catch (e) {
        const changed = e instanceof CalError && (e.why === "conflict" || e.why === "gone");
        if (!changed) setUndos((list) => [...list, last]); // not done: it can be asked again
        setNotice({
          text: changed ? `"${last.title}" has changed since then, so it was not undone.` : `Not undone: ${saying(e)}`,
          warning: true,
        });
      } finally {
        lock(false);
        void refresh();
      }
    },
  };
}

export type CalendarWrites = ReturnType<typeof useCalendarWrites>;
