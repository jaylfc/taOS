/** The phone face: the month, a week strip and the picked day's list. Sheets come from below. */
import { CalendarDays, ChevronLeft, ChevronRight, Plus } from "lucide-react";
import { PillButton } from "@/components/look/PillButton";
import { RoundButton } from "@/components/look/RoundButton";
import { FOCUS_INSET, MOTION } from "@/components/look/styles";
import { cn } from "@/lib/utils";
import { type Actions, useDayMenu } from "./parts";
import { Agenda } from "./Sidebar";
import type { ReactNode } from "react";
import { addDays, dateOf, dayName, monthName, weekOf, WEEKDAYS } from "./time";
import type { CalendarData } from "./use-calendar-data";

function Tile({ day, data, actions }: { day: string; data: CalendarData; actions: Actions }) {
  const menu = useDayMenu(day, actions, undefined, data.status !== "refused");
  const chosen = day === data.selected;
  const d = dateOf(day);
  return (
    <div {...menu.bind} className="min-w-0 flex-1">
      <button
        type="button"
        aria-label={`${dayName(day)}${day === data.today ? ", today" : ""}`}
        aria-pressed={chosen}
        onClick={() => data.select(day)}
        className={cn(
          "flex h-16 w-full flex-col items-center justify-center rounded-xl", FOCUS_INSET, MOTION,
          chosen ? "bg-accent text-on-accent" : "bg-shell-surface text-shell-text",
          day === data.today && !chosen && "ring-2 ring-inset ring-accent",
        )}
      >
        <span className="text-[11px]">{WEEKDAYS[d.getDay()]!.slice(0, 3)}</span>
        <span className="text-[16px] font-bold tabular-nums">{d.getDate()}</span>
      </button>
      {menu.node}
    </div>
  );
}

interface Props {
  data: CalendarData;
  actions: Actions;
  /** What stands in the list's place when the events cannot be had. */
  stuck: ReactNode;
  onCalendars: () => void;
}

export function PhoneView({ data, actions, stuck, onCalendars }: Props) {
  const first = weekOf(data.anchor);
  return (
    <div className="flex min-h-0 min-w-0 flex-1 flex-col gap-3 px-3 pt-3">
      <div className="flex flex-wrap items-center gap-2">
        <h2 className="m-0 min-w-0 flex-1 truncate text-[22px] font-bold max-[379px]:text-[18px]">
          {monthName(data.anchor)} {data.anchor.slice(0, 4)}
        </h2>
        <RoundButton icon={CalendarDays} label="Calendars" onClick={onCalendars} />
        {data.status !== "refused" && (
          <PillButton variant="primary" icon={Plus} accessibleName="New Event" onClick={() => actions.create()}>New</PillButton>
        )}
      </div>
      <div className="flex items-center gap-2">
        <RoundButton icon={ChevronLeft} label="Previous week" onClick={() => data.step(-1)} />
        <PillButton className="flex-1" onClick={data.goToday}>Today</PillButton>
        <RoundButton icon={ChevronRight} label="Next week" onClick={() => data.step(1)} />
      </div>
      <div role="group" aria-label="Days of the week" className="flex gap-1">
        {Array.from({ length: 7 }, (_, i) => addDays(first, i)).map((day) => (
          <Tile key={day} day={day} data={data} actions={actions} />
        ))}
      </div>
      <div className="min-h-0 flex-1 overflow-y-auto pb-24">
        {stuck ?? (data.loaded ? <Agenda data={data} actions={actions} large /> : (
          <div role="status" aria-label="Loading the calendar" className="flex flex-col gap-2">
            {[0, 1, 2].map((i) => <div key={i} className="h-[72px] rounded-xl bg-shell-surface-active motion-safe:animate-pulse" />)}
          </div>
        ))}
      </div>
    </div>
  );
}
