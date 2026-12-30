import { ChevronLeft, ChevronRight } from "lucide-react";
import { RoundButton } from "@/components/look/RoundButton";
import { FOCUS_INSET, MOTION } from "@/components/look/styles";
import { cn } from "@/lib/utils";
import { useDayMenu, type Actions } from "./parts";
import { addDays, dateOf, longDate, monthName, weekOf, WEEKDAYS } from "./time";

interface Props {
  anchor: string;
  selected: string;
  today: string;
  actions: Actions;
  canCreate?: boolean;
  onSelect: (day: string) => void;
  onStep: (n: number) => void;
  onOpenDay: (day: string) => void;
}

function Day({ day, anchor, selected, today, actions, canCreate, onSelect, onOpenDay }: Omit<Props, "onStep"> & { day: string }) {
  const menu = useDayMenu(day, actions, onOpenDay, canCreate !== false);
  const current = day.slice(0, 7) === anchor.slice(0, 7);
  const isToday = day === today;
  const chosen = day === selected;
  return (
    <div
      {...menu.bind}
      role="gridcell"
      className={cn("flex justify-center rounded-lg", current ? "text-shell-text hover:bg-shell-surface" : "text-shell-text-tertiary")}
    >
      <button
        type="button"
        data-testid="calendar-day"
        data-date-key={day}
        aria-pressed={chosen}
        aria-label={`${longDate(day)}${current ? "" : " (other month)"}${isToday ? ", today" : ""}`}
        onClick={() => onSelect(day)}
        onDoubleClick={() => onOpenDay(day)}
        className={cn(
          "flex size-7 items-center justify-center rounded-full text-[12px] tabular-nums max-md:size-10", FOCUS_INSET, MOTION,
          isToday && chosen ? "bg-accent font-bold text-on-accent"
            : chosen ? "bg-accent/25 ring-1 ring-inset ring-accent"
              : isToday ? "font-bold text-accent ring-1 ring-inset ring-accent"
                : current ? "text-shell-text hover:bg-shell-surface-active" : "text-shell-text-secondary",
        )}
      >
        {dateOf(day).getDate()}
      </button>
      {menu.node}
    </div>
  );
}

/** The small month: every day can be picked; its own arrows change the month. */
export function MiniMonth(props: Props) {
  const { anchor, onStep } = props;
  const first = weekOf(`${anchor.slice(0, 8)}01`);
  const days = Array.from({ length: 42 }, (_, i) => addDays(first, i));
  const title = `${monthName(anchor)} ${anchor.slice(0, 4)}`;
  return (
    <section data-testid="calendar-mini" aria-label="Month" className="rounded-2xl bg-shell-surface p-2.5">
      <div className="flex items-center justify-between gap-1 pb-1">
        <h3 className="m-0 min-w-0 truncate pl-1.5 text-[13px] font-bold">{title}</h3>
        <div className="flex gap-1">
          <RoundButton icon={ChevronLeft} label="Previous month" onClick={() => onStep(-1)} className="size-7" />
          <RoundButton icon={ChevronRight} label="Next month" onClick={() => onStep(1)} className="size-7" />
        </div>
      </div>
      <div role="row" className="grid grid-cols-7 text-center text-[11px] text-shell-text-secondary">
        {days.slice(0, 7).map((d) => (
          <div key={d} role="columnheader" aria-label={WEEKDAYS[dateOf(d).getDay()]} className="py-1">
            {WEEKDAYS[dateOf(d).getDay()]!.slice(0, 3)}
          </div>
        ))}
      </div>
      <div role="grid" aria-label={title} className="grid grid-cols-7 gap-y-0.5">
        {days.map((day) => <Day key={day} day={day} {...props} />)}
      </div>
    </section>
  );
}
