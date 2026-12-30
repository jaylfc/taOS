import { useEffect, useRef, useState } from "react";
import { FOCUS_INSET } from "@/components/look/styles";
import { cn } from "@/lib/utils";
import { itemOf, onDay } from "./model";
import { EventChip, useDayMenu, type Actions } from "./parts";
import { addDays, dateOf, dayName, weekOf, WEEKDAYS } from "./time";
import type { Calendar, CalEvent } from "./types";

interface Props {
  anchor: string;
  selected: string;
  today: string;
  events: CalEvent[];
  calendars: Calendar[];
  actions: Actions;
  canCreate?: boolean;
  onSelect: (day: string) => void;
  onOpenDay: (day: string) => void;
}

function Cell({ day, room, ...p }: Props & { day: string; room: number }) {
  const menu = useDayMenu(day, p.actions, p.onOpenDay, p.canCreate !== false);
  const inMonth = day.slice(0, 7) === p.anchor.slice(0, 7);
  // all-day first, then by time
  const items = p.events
    .filter((e) => onDay(e, day))
    .sort((a, b) => Number(b.all_day) - Number(a.all_day))
    .map((e) => itemOf(e, day, p.calendars));
  const shown = items.length <= room ? items.length : Math.max(0, room - 1);
  const count = `${items.length} event${items.length === 1 ? "" : "s"}`;
  return (
    <div
      {...menu.bind}
      role="gridcell"
      aria-selected={day === p.selected}
      data-testid={`cal-month-${day}`}
      onClick={() => p.onSelect(day)}
      onDoubleClick={() => { if (p.canCreate !== false) p.actions.create(day); }}
      className={cn(
        "flex min-h-0 min-w-0 flex-col gap-px overflow-hidden border-l border-t border-shell-border p-0.5",
        !inMonth && "bg-shell-surface", day === p.selected && day !== p.today && "bg-shell-surface-active/50",
      )}
    >
      <button
        type="button"
        aria-label={`${dayName(day)}, ${count}`}
          onClick={(e) => { e.stopPropagation(); p.onOpenDay(day); }}
          onDoubleClick={(e) => e.stopPropagation()}
          className={cn(
          "ml-1 mt-0.5 flex size-6 shrink-0 items-center justify-center rounded-full text-[12px] font-bold tabular-nums",
          day === p.today ? "bg-accent text-on-accent" : inMonth ? "text-shell-text" : "text-shell-text-secondary",
          FOCUS_INSET,
        )}
      >
        {dateOf(day).getDate()}
      </button>
      {items.slice(0, shown).map((item) => (
        <EventChip key={item.key} item={item} filled={item.event.all_day} actions={p.actions} className="h-[22px] shrink-0" />
      ))}
      {items.length > shown && (
        <button
          type="button"
          onClick={(e) => { e.stopPropagation(); p.onOpenDay(day); }}
          onDoubleClick={(e) => e.stopPropagation()}
          aria-label={`${items.length - shown} more, ${dayName(day)}`}
          className={cn("h-[22px] shrink-0 rounded-md px-1.5 text-left text-[12px] font-bold text-shell-text-secondary", FOCUS_INSET)}
        >
          {items.length - shown} more
        </button>
      )}
      {menu.node}
    </div>
  );
}

export function MonthView(props: Props) {
  const first = weekOf(`${props.anchor.slice(0, 8)}01`);
  const days = Array.from({ length: 42 }, (_, i) => addDays(first, i));
  const grid = useRef<HTMLDivElement>(null);
  const [height, setHeight] = useState(600);
  useEffect(() => {
    const el = grid.current;
    if (!el || typeof ResizeObserver === "undefined") return;
    const watch = new ResizeObserver(() => el.clientHeight && setHeight(el.clientHeight));
    watch.observe(el);
    return () => watch.disconnect();
  }, []);
  const room = Math.max(0, Math.floor((height / 6 - 32) / 23));
  return (
    <div className="flex min-h-0 min-w-0 flex-1 flex-col pr-2">
      <div role="row" className="grid h-7 shrink-0 grid-cols-7 items-center text-center text-[11px] font-bold text-shell-text-secondary">
        {days.slice(0, 7).map((d) => (
          <div key={d} role="columnheader" aria-label={WEEKDAYS[dateOf(d).getDay()]}>
            {WEEKDAYS[dateOf(d).getDay()]!.slice(0, 3)}
          </div>
        ))}
      </div>
      <div ref={grid} role="grid" aria-label="Month view" className="grid min-h-0 flex-1 grid-cols-7 grid-rows-6 border-b border-r border-shell-border">
        {days.map((day) => <Cell key={day} day={day} room={room} {...props} />)}
      </div>
    </div>
  );
}
