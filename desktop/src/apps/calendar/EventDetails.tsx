/** What an event says, and what can be done with it: a new date and time, next week, edit, delete.
 *  Beside the event on a desktop, a sheet from below on a phone. */
import { Pencil, Trash2, X } from "lucide-react";
import { useEffect, useLayoutEffect, useRef, useState, type CSSProperties, type RefObject } from "react";
import { Avatar } from "@/components/look/Avatar";
import { PillButton } from "@/components/look/PillButton";
import { RoundButton } from "@/components/look/RoundButton";
import { hueVar } from "@/components/look/tone";
import { useFocusTrap } from "@/hooks/use-focus-trap";
import { cn } from "@/lib/utils";
import { SideLabel } from "./parts";
import { Input, Problem } from "./fields";
import { formFor } from "./form";
import { endOf, firstDayOf, rangeText, repeats, startOf, toneOf } from "./model";
import { addDays, dateOf, localZone, shortDate, showTime, timeText, wallIn, WEEKDAYS } from "./time";
import type { Calendar, CalEvent } from "./types";

interface Props {
  event: CalEvent;
  calendar?: Calendar;
  anchor: HTMLElement | null;
  root: RefObject<HTMLElement | null>;
  compact: boolean;
  saving: boolean;
  /** A question lies over it: Escape is the question's. */
  covered: boolean;
  onReschedule: (when: { date: string; start: string; end: string; version: number }) => string;
  onNextWeek: () => void;
  onEdit: () => void;
  onDelete: () => void;
  onClose: () => void;
}

export function whenText(e: CalEvent): string {
  const first = firstDayOf(e);
  const last = e.all_day ? addDays(e.end, -1) : firstDayOf({ ...e, start: e.end });
  if (e.all_day) return `${shortDate(first)}${last > first ? ` - ${shortDate(last)}` : ""} · All day`;
  if (last > first) return `${shortDate(first)} ${timeText(startOf(e))} - ${shortDate(last)} ${timeText(endOf(e))}`;
  return `${shortDate(first)} · ${rangeText(e)}`;
}

/** The event keeps its own zone: say what it reads there when that differs from here. */
export function zoneText(e: CalEvent): string {
  if (e.all_day || !e.tzid) return "";
  const at = startOf(e);
  if (wallIn(at, e.tzid) === wallIn(at, localZone())) return "";
  const there = (ms: number) => showTime(new Date(wallIn(ms, e.tzid!)).toISOString().slice(11, 16));
  return `${there(at)} - ${there(endOf(e))} in ${e.tzid.split("/").pop()!.replace(/_/g, " ")}`;
}

export function EventDetails(p: Props) {
  const { event: e, compact } = p;
  const box = useRef<HTMLDivElement>(null);
  const info = formFor(e);
  const [typed, setTyped] = useState({ date: info.date, start: info.start, end: info.end });
  const [before, setBefore] = useState(info);
  const [problem, setProblem] = useState("");
  const [place, setPlace] = useState<CSSProperties>({});
  useFocusTrap(box, true);

  // the event changed under us: take theirs, but never over what is being typed
  if (before.key !== info.key || before.version !== info.version) {
    const same = before.key === info.key;
    setTyped((now) => ({
      date: same && now.date !== before.date ? now.date : info.date,
      start: same && now.start !== before.start ? now.start : info.start,
      end: same && now.end !== before.end ? now.end : info.end,
    }));
    setBefore(info);
    setProblem("");
  }

  const close = useRef(p.onClose);
  const covered = useRef(p.covered);
  close.current = p.covered ? () => {} : p.onClose;
  covered.current = p.covered;
  useEffect(() => {
    const onKey = (ev: KeyboardEvent) => {
      if (ev.key !== "Escape" || ev.isComposing || document.querySelector("[role='menu']")) return;
      if (covered.current) return;
      ev.preventDefault();
      ev.stopPropagation();
      close.current();
    };
    document.addEventListener("keydown", onKey, true);
    return () => document.removeEventListener("keydown", onKey, true);
  }, []);

  useLayoutEffect(() => {
    const el = box.current;
    const root = p.root.current;
    if (compact || !el || !root) return;
    const frame = root.getBoundingClientRect();
    const by = p.anchor?.isConnected ? p.anchor.getBoundingClientRect() : null;
    const width = el.offsetWidth;
    const height = el.offsetHeight;
    let left = (frame.width - width) / 2;
    let top = (frame.height - height) / 2;
    if (by) {
      left = by.right - frame.left + 8;
      if (left + width > frame.width - 8) left = by.left - frame.left - width - 8;
      top = by.top - frame.top;
    }
    setPlace({
      left: Math.max(8, Math.min(left, frame.width - width - 8)),
      top: Math.max(8, Math.min(top, frame.height - height - 8)),
    });
  }, [compact, p.anchor, p.root, e.id, e.version]);

  const next = addDays(firstDayOf(e), 7);
  const set = (field: keyof typeof typed) => (value: string) => {
    setTyped((now) => ({ ...now, [field]: value }));
    setProblem("");
  };
  const save = () => setProblem(p.onReschedule({ ...typed, version: e.version }));
  const lines = [zoneText(e), repeats(e) ? "Repeats" : "", p.calendar?.name ?? "", e.location ?? ""].filter(Boolean);

  const sheet = (
    <div
      ref={box}
      role="dialog"
      aria-modal="true"
      aria-label={e.title}
      tabIndex={-1}
      style={compact ? undefined : place}
      className={cn(
        "z-30 flex flex-col gap-3 overflow-y-auto border border-shell-border-strong bg-shell-bg p-4 text-shell-text shadow-2xl",
        compact
          ? "fixed inset-x-0 bottom-0 z-[10001] max-h-[85%] rounded-t-3xl pb-[calc(env(safe-area-inset-bottom)+1rem)]"
          : "absolute max-h-[calc(100%-1rem)] w-[20rem] rounded-2xl",
      )}
    >
      <div className="flex items-start gap-2">
        <span aria-hidden="true" style={{ "--tone": hueVar(toneOf(p.calendar?.color)) } as CSSProperties} className="mt-1.5 size-2.5 shrink-0 rounded-[3px] bg-[var(--tone)]" />
        <h3 className="m-0 line-clamp-4 min-w-0 flex-1 text-[17px] font-bold [overflow-wrap:anywhere]">{e.title}</h3>
        <RoundButton icon={X} label="Close" onClick={p.onClose} />
      </div>
      <div className="flex flex-col gap-0.5">
        <p className="m-0 text-[14px] tabular-nums">{whenText(e)}</p>
        {lines.map((line) => <p key={line} className="m-0 text-[12px] text-shell-text-secondary [overflow-wrap:anywhere]">{line}</p>)}
      </div>
      {e.notes && <p className="m-0 max-h-40 shrink-0 overflow-y-auto whitespace-pre-wrap text-[14px] [overflow-wrap:anywhere]">{e.notes}</p>}
      {!!e.attendees?.length && (
        <div className="flex flex-col gap-1.5">
          <SideLabel>People</SideLabel>
          <ul className="m-0 flex max-h-40 list-none flex-col gap-1.5 overflow-y-auto p-0">
            {e.attendees.map((who, i) => (
              <li key={`${who.email}-${i}`} className="flex items-center gap-2">
                <Avatar id={who.email || who.name} name={who.name || who.email} size={32} person />
                <span className="flex min-w-0 flex-col">
                  <span className="truncate text-[14px]">{who.name || who.email}</span>
                  {who.name && who.email && <span className="truncate text-[12px] text-shell-text-secondary">{who.email}</span>}
                </span>
              </li>
            ))}
          </ul>
        </div>
      )}
      <form noValidate className="flex shrink-0 flex-col gap-2 border-t border-shell-border pt-3" onSubmit={(ev) => { ev.preventDefault(); save(); }}>
        <Input label="Event date" type="date" value={typed.date} onChange={(ev) => set("date")(ev.target.value)} />
        {!e.all_day && (
          <div className="flex items-center gap-2 max-md:flex-col">
            <Input label="Start time" type="time" value={typed.start} onChange={(ev) => set("start")(ev.target.value)} />
            <span className="text-[13px] text-shell-text-secondary">to</span>
            <Input label="End time" type="time" value={typed.end} onChange={(ev) => set("end")(ev.target.value)} />
          </div>
        )}
        <Problem>{problem}</Problem>
        <PillButton type="submit" accessibleName="Save date and time" disabled={p.saving}>Save date and time</PillButton>
      </form>
      <PillButton variant="primary" className="shrink-0" onClick={p.onNextWeek} disabled={p.saving}>
        Move to Next Week ({WEEKDAYS[dateOf(next).getDay()]!.slice(0, 3)} {dateOf(next).getDate()})
      </PillButton>
      <div className="flex shrink-0 gap-2">
        <PillButton icon={Pencil} className="flex-1" onClick={p.onEdit}>Edit</PillButton>
        <PillButton icon={Trash2} className="flex-1" danger onClick={p.onDelete} disabled={p.saving}>Delete</PillButton>
      </div>
    </div>
  );
  if (!compact) return sheet;
  return (
    <>
      <div aria-hidden="true" onClick={p.onClose} className="fixed inset-0 z-[10000] bg-shell-bg-deep/60" />
      {sheet}
    </>
  );
}
