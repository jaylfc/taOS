import { CalendarDays, ChevronLeft, ChevronRight, Plus } from "lucide-react";
import { PillButton } from "@/components/look/PillButton";
import { RoundButton } from "@/components/look/RoundButton";
import { Segmented } from "@/components/look/Segmented";
import { viewTitle } from "./model";
import type { View } from "./types";

const VIEWS: Array<{ id: View; label: string; hint: string }> = [
  { id: "day", label: "Day", hint: "Day (1)" },
  { id: "week", label: "Week", hint: "Week (2)" },
  { id: "month", label: "Month", hint: "Month (3)" },
];

interface Props {
  view: View;
  anchor: string;
  /** The side column is away: the calendar switches are behind a button. */
  listCalendars: boolean;
  onStep: (n: number) => void;
  onToday: () => void;
  onView: (view: View) => void;
  onCalendars: () => void;
  /** Left out for an account that may not use the calendar. */
  onNew?: () => void;
}

export function Toolbar(p: Props) {
  return (
    <header className="flex shrink-0 flex-wrap items-center gap-x-3 gap-y-2 border-b border-shell-border px-4 py-2.5">
      <div className="flex min-w-0 flex-auto items-center gap-2">
        <h2 className="m-0 min-w-0 truncate text-[20px] font-bold">{viewTitle(p.view, p.anchor)}</h2>
        <RoundButton icon={ChevronLeft} label={`Previous ${p.view}`} onClick={() => p.onStep(-1)} />
        <PillButton onClick={p.onToday} title="Today (T)">Today</PillButton>
        <RoundButton icon={ChevronRight} label={`Next ${p.view}`} onClick={() => p.onStep(1)} />
        {p.listCalendars && <RoundButton icon={CalendarDays} label="Calendars" onClick={p.onCalendars} />}
      </div>
      <Segmented label="View" options={VIEWS} value={p.view} onPick={p.onView} />
      <div className="flex flex-auto justify-end">
        {p.onNew && <PillButton variant="primary" icon={Plus} onClick={p.onNew} title="New event (N)">New Event</PillButton>}
      </div>
    </header>
  );
}
