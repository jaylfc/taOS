/** The small month, the calendars with their switches, and what is on tomorrow (or the picked day). */
import { Eye, EyeOff, ListFilter } from "lucide-react";
import type { CSSProperties } from "react";
import { Toggle } from "@/components/look/Toggle";
import { hueVar } from "@/components/look/tone";
import { useMenu } from "@/components/look/use-menu";
import { MiniMonth } from "./MiniMonth";
import { AgendaCard, SideLabel, type Actions } from "./parts";
import { agendaTitle, itemOf, onDay, toneOf } from "./model";
import { longDate } from "./time";
import type { Calendar } from "./types";
import type { CalendarData } from "./use-calendar-data";

function CalendarRow({ calendar, data }: { calendar: Calendar; data: CalendarData }) {
  const shown = !data.hidden.has(calendar.id);
  const menu = useMenu(() => [
    {
      id: "toggle", label: shown ? "Hide" : "Show",
      icon: shown ? <EyeOff size={14} /> : <Eye size={14} />,
      action: () => data.setShown(calendar.id, !shown),
    },
    {
      id: "only", label: "Show only this one", icon: <ListFilter size={14} />,
      action: () => data.calendars.forEach((c) => data.setShown(c.id, c.id === calendar.id)),
    },
  ]);
  return (
    <li {...menu.bind} className="flex min-h-9 items-center gap-2.5 px-1 max-md:min-h-11">
      <span aria-hidden="true" style={{ "--tone": hueVar(toneOf(calendar.color)) } as CSSProperties} className="size-2.5 shrink-0 rounded-[3px] bg-[var(--tone)]" />
      <span className="min-w-0 flex-1 truncate text-[14px]" title={calendar.name}>{calendar.name}</span>
      <Toggle label={`Show ${calendar.name}`} checked={shown} onChange={(on) => data.setShown(calendar.id, on)} />
      {menu.node}
    </li>
  );
}

export function CalendarList({ data }: { data: CalendarData }) {
  if (!data.calendars.length) {
    if (!data.loaded) return null;
    return <p className="m-0 px-1 text-[13px] text-shell-text-secondary">Your first event makes your first calendar.</p>;
  }
  return (
    <ul aria-label="Calendars" className="m-0 flex list-none flex-col gap-0.5 p-0">
      {data.calendars.map((c) => <CalendarRow key={c.id} calendar={c} data={data} />)}
    </ul>
  );
}

export function Agenda({ data, actions, large }: { data: CalendarData; actions: Actions; large?: boolean }) {
  const day = data.agenda;
  const items = data.events.filter((e) => onDay(e, day)).map((e) => itemOf(e, day, data.calendars));
  return (
    <section id="calendar-day-panel" role="tabpanel" aria-label={`Agenda for ${longDate(day)}`} className="flex flex-col gap-2">
      <SideLabel>
        <span aria-hidden="true">{agendaTitle(day, data.today)}</span>
        <span className="sr-only">{longDate(day)}</span>
      </SideLabel>
      {items.map((item) => <AgendaCard key={item.key} item={item} actions={actions} large={large} />)}
      {!items.length && !large && (
        <p className="m-0 px-1 text-[13px] text-shell-text-secondary">{data.current ? "Nothing planned" : "Not loaded"}</p>
      )}
      {!items.length && large && !data.current && <p className="m-0 px-1 text-[13px] text-shell-text-secondary">Not loaded</p>}
      {!items.length && large && data.current && (
        <div className="flex flex-col items-center gap-1 px-6 py-10 text-center">
          <p className="m-0 text-[15px] font-bold">Nothing planned</p>
          <p className="m-0 text-[13px] text-shell-text-secondary">Tap New to add something.</p>
        </div>
      )}
    </section>
  );
}

export function Sidebar({ data, actions }: { data: CalendarData; actions: Actions }) {
  return (
    <aside aria-label="Calendar side column" className="flex w-64 shrink-0 flex-col gap-4 overflow-y-auto border-r border-shell-border p-3">
      <MiniMonth
        anchor={data.anchor} selected={data.selected} today={data.today} actions={actions}
        canCreate={data.status !== "refused"}
        onSelect={data.select} onStep={data.stepMonth} onOpenDay={data.openDay}
      />
      {data.calendars.length > 0 && (
        <section className="flex flex-col gap-1">
          <SideLabel>Calendars</SideLabel>
          <CalendarList data={data} />
        </section>
      )}
      <div className="border-t border-shell-border" />
      <Agenda data={data} actions={actions} />
    </aside>
  );
}
