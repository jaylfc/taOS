import { useEffect, useRef, useState, type KeyboardEvent } from "react";
import { ChevronLeft, ChevronRight } from "lucide-react";
import { cn } from "@/lib/utils";
import { RoundButton, useMenu } from "@/components/look";
import { MUTED } from "./parts";
import { addDays, formatDay, today } from "./words";

const WEEK = ["Mo", "Tu", "We", "Th", "Fr", "Sa", "Su"];

/** The same day a month away, or the month's last when it has no such day. */
export function addMonths(day: string, n: number): string {
  const [y = 0, m = 1, d = 1] = day.split("-").map(Number);
  const last = new Date(Date.UTC(y, m - 1 + n + 1, 0)).getUTCDate();
  return new Date(Date.UTC(y, m - 1 + n, Math.min(d, last))).toISOString().slice(0, 10);
}

function Day({ day, chosen, now, at, onPick }: {
  day: string; chosen: boolean; now: string; at: boolean; onPick: () => void;
}) {
  const name = formatDay(day, { day: "numeric", month: "long", year: "numeric" });
  const menu = useMenu(() => [{ label: `Show ${name}`, action: onPick }]);
  return (
    <td className="p-0 text-center">
      <button type="button" data-day={day} disabled={day > now} tabIndex={at ? 0 : -1}
        aria-label={`${name}${day === now ? ", today" : ""}`} aria-pressed={chosen}
        onClick={onPick} {...menu.bind}
        className={cn(
          "mx-auto flex size-9 items-center justify-center rounded-full text-sm tabular-nums outline-none focus-visible:ring-2 focus-visible:ring-accent max-md:size-11",
          chosen ? "bg-accent font-bold text-on-accent"
            : day === now ? "font-bold text-accent-strong enabled:hover:bg-shell-surface-hover"
            : "enabled:hover:bg-shell-surface-hover disabled:opacity-50",
        )}>
        {Number(day.slice(8))}
      </button>
      {menu.node}
    </td>
  );
}

/** One month. Arrows move by a day and a week, Page Up and Down by a month. */
export function MonthGrid({ selected, onPick }: { selected: string; onPick: (day: string) => void }) {
  const now = today();
  const [cursor, setCursor] = useState(selected);
  useEffect(() => setCursor(selected), [selected]);
  const table = useRef<HTMLTableElement>(null);
  const first = `${cursor.slice(0, 7)}-01`;
  const lead = (new Date(`${first}T12:00:00Z`).getUTCDay() + 6) % 7;
  const length = Number(addDays(addMonths(first, 1), -1).slice(8));
  const cells = [...Array<null>(lead).fill(null),
    ...Array.from({ length }, (_, i) => addDays(first, i))];
  const weeks = Array.from({ length: Math.ceil(cells.length / 7) }, (_, i) => cells.slice(i * 7, i * 7 + 7));

  const go = (day: string) => {
    const to = day > now ? now : day;
    setCursor(to);
    setTimeout(() => table.current?.querySelector<HTMLElement>(`[data-day="${to}"]`)?.focus(), 0);
  };
  const keys = (e: KeyboardEvent) => {
    const step = { ArrowLeft: -1, ArrowRight: 1, ArrowUp: -7, ArrowDown: 7 }[e.key];
    const month = { PageUp: -1, PageDown: 1 }[e.key];
    if (step === undefined && month === undefined) return;
    e.preventDefault();
    go(step !== undefined ? addDays(cursor, step) : addMonths(cursor, month!));
  };

  return (
    <div className="w-full rounded-[20px] bg-shell-surface p-3">
      <div className="flex items-center gap-2 pl-2">
        <span aria-live="polite" className="min-w-0 flex-1 text-sm font-semibold">
          {formatDay(first, { month: "long", year: "numeric" })}
        </span>
        <RoundButton icon={ChevronLeft} label="Previous month" onClick={() => setCursor(addMonths(cursor, -1))} />
        <RoundButton icon={ChevronRight} label="Next month" disabled={cursor.slice(0, 7) >= now.slice(0, 7)}
          onClick={() => setCursor(addMonths(cursor, 1) > now ? now : addMonths(cursor, 1))} />
      </div>
      <table ref={table} aria-label="Calendar" onKeyDown={keys} className="w-full table-fixed border-collapse">
        <thead>
          <tr>{WEEK.map((d) => <th key={d} scope="col" className={cn("py-1 text-[11px] font-medium", MUTED)}>{d}</th>)}</tr>
        </thead>
        <tbody>
          {weeks.map((week, i) => (
            <tr key={i}>
              {week.map((day, j) => day
                ? <Day key={day} day={day} now={now} chosen={day === selected} at={day === cursor} onPick={() => { setCursor(day); onPick(day); }} />
                : <td key={j} />)}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}
