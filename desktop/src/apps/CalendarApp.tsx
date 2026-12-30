/** Calendar: day, week and month over the person's calendars; narrow, a week strip and a day list.
 *  Keys: 1 Day, 2 Week, 3 Month, T Today, Left/Right back and forward, N or C New Event,
 *  Ctrl+Z undo, Escape close. On an event: Enter details, Alt+arrows move, Alt+Shift+Up/Down
 *  resize, Delete removes. */
import { useEffect, useMemo, useRef, useState, type KeyboardEvent } from "react";
import { Dialog } from "@/components/look/Dialog";
import { PillButton } from "@/components/look/PillButton";
import { useCompact } from "@/components/look/use-compact";
import { EventDetails } from "./calendar/EventDetails";
import { EventEditor } from "./calendar/EventEditor";
import { MonthView } from "./calendar/MonthView";
import { PhoneView } from "./calendar/PhoneView";
import { ScopeDialog } from "./calendar/ScopeDialog";
import { CalendarList, Sidebar } from "./calendar/Sidebar";
import { TimeGrid } from "./calendar/TimeGrid";
import { Toolbar } from "./calendar/Toolbar";
import { newDraft } from "./calendar/create";
import { blank, formFor } from "./calendar/form";
import { buildGrid } from "./calendar/grid-model";
import { afterDayOf, firstDayOf, rangeFor } from "./calendar/model";
import type { Actions } from "./calendar/parts";
import { AwayBanner, Empty, NoticeBar, Skeleton, Stuck } from "./calendar/states";
import { addDays } from "./calendar/time";
import type { View } from "./calendar/types";
import { useCalendarData } from "./calendar/use-calendar-data";
import { useCalendarWrites } from "./calendar/use-calendar-writes";

/** Under this width of the window there is no room for the side column. */
const SIDE_FROM = 980;
const VIEW_KEYS: Record<string, View> = { "1": "day", "2": "week", "3": "month" };

export function CalendarApp({ windowId: _windowId }: { windowId: string }) {
  const root = useRef<HTMLDivElement>(null);
  const compact = useCompact(root);
  const data = useCalendarData(compact);
  const writes = useCalendarWrites(data);
  const [open, setOpen] = useState<{ key: string; anchor: HTMLElement | null } | null>(null);
  const [picking, setPicking] = useState(false);
  const [narrow, setNarrow] = useState(false);
  const opener = useRef<HTMLElement | null>(null);
  const openEvent = open ? data.eventFor(open.key) : undefined;

  useEffect(() => {
    const el = root.current;
    if (!el || typeof ResizeObserver === "undefined") return;
    const watch = new ResizeObserver(() => setNarrow(el.clientWidth > 0 && el.clientWidth < SIDE_FROM));
    watch.observe(el);
    return () => watch.disconnect();
  }, []);

  // the open card follows a changed occurrence to its own row, and closes when it is gone
  useEffect(() => {
    if (writes.moved) setOpen((now) => (now?.key !== writes.moved!.from ? now : writes.moved!.to ? { ...now, key: writes.moved!.to } : null));
  }, [writes.moved]);

  // what was focused may be gone after a change (a deleted event): keys must still reach the app
  useEffect(() => {
    if (writes.notice && document.activeElement === document.body) root.current?.focus({ preventScroll: true });
  }, [writes.notice, data.events]);

  const close = () => {
    setOpen(null);
    const back = opener.current;
    (back?.isConnected ? back : root.current)?.focus();
  };

  const actions: Actions = {
    open(key, anchor) {
      opener.current = anchor;
      setOpen({ key, anchor });
    },
    edit(key) {
      const event = data.eventFor(key);
      if (!event) return;
      setOpen(null);
      writes.begin(formFor(event), newDraft());
    },
    nextWeek: writes.nextWeek,
    remove: writes.remove,
    create(day, at) {
      if (data.status === "refused") return;
      setOpen(null);
      writes.begin(blank(day ?? data.selected, data.today, data.calendars, at), newDraft());
    },
  };

  const [first, after] = rangeFor(data.view, data.anchor);
  const grid = useMemo(() => {
    if (data.view === "month") return null;
    const columns = data.view === "day" ? [first] : Array.from({ length: 7 }, (_, i) => addDays(first, i));
    return buildGrid(columns, data.events, data.calendars);
  }, [data.view, first, data.events, data.calendars]);
  const nothing = data.status === "ready" && data.current && !data.events.some((e) => firstDayOf(e) < after && afterDayOf(e) > first);

  const onKeyDown = (e: KeyboardEvent<HTMLDivElement>) => {
    const target = e.target as HTMLElement;
    // dialogs are portals: their keys bubble here through React, not through the page
    if (e.defaultPrevented || !e.currentTarget.contains(target) || writes.editing || writes.question || picking) return;
    if (target.closest("input, textarea, select, [role='dialog'], [role='menu']")) return;
    const key = e.key.toLowerCase();
    if ((e.ctrlKey || e.metaKey) && key === "z") void writes.undo();
    else if (e.altKey || ((e.ctrlKey || e.metaKey) && key !== "n")) return;
    else if (key === "n" || key === "c") { if (data.status !== "refused") actions.create(); }
    else if (VIEW_KEYS[key] && !compact) data.setView(VIEW_KEYS[key]!);
    else if (openEvent) return;
    else if (key === "t") data.goToday();
    else if (key === "arrowleft") data.step(-1);
    else if (key === "arrowright") data.step(1);
    else return;
    e.preventDefault();
  };

  const refused = data.status === "refused";
  // the month and day picking still work: only the events' place says what is wrong
  const stuck = refused || (data.status === "away" && !data.loaded)
    ? <Stuck refused={refused} problem={data.problem} onRetry={() => void data.refresh()} />
    : null;

  return (
    <div
      ref={root}
      tabIndex={-1}
      onKeyDown={onKeyDown}
      aria-label="Calendar"
      role="region"
      className="relative flex h-full min-h-0 flex-col overflow-hidden bg-shell-bg text-shell-text outline-none select-none"
    >
      {!compact && (
        <Toolbar
          view={data.view} anchor={data.anchor} listCalendars={narrow}
          onStep={data.step} onToday={data.goToday} onView={data.setView}
          onCalendars={() => setPicking(true)} onNew={refused ? undefined : () => actions.create()}
        />
      )}
      {data.status === "away" && data.loaded && <AwayBanner onRetry={() => void data.refresh()} />}
      <div className="flex min-h-0 flex-1">
        {compact ? (
          <PhoneView data={data} actions={actions} stuck={stuck} onCalendars={() => setPicking(true)} />
        ) : (
          <>
            {!narrow && <Sidebar data={data} actions={actions} />}
            <div className="relative flex min-w-0 flex-1">
              {stuck ?? (!data.loaded ? <Skeleton /> : grid ? (
                <TimeGrid
                  grid={grid} today={data.today} selected={data.selected} marked={data.agenda} now={data.now}
                  openKey={open?.key ?? ""} ready={data.loaded} actions={actions} canCreate={data.status !== "refused"}
                  onSelect={data.select} onOpenDay={data.openDay} onDismiss={() => setOpen(null)}
                  onMove={(key, days, rows) => writes.moveBy(key, days, rows, grid.columns)}
                  onResize={writes.resizeBy}
                />
              ) : (
                <MonthView
                  anchor={data.anchor} selected={data.selected} today={data.today} events={data.events}
                  calendars={data.calendars} actions={actions} canCreate={data.status !== "refused"} onSelect={data.select} onOpenDay={data.openDay}
                />
              ))}
              {nothing && grid && <Empty />}
            </div>
          </>
        )}
      </div>
      {openEvent && (
        <EventDetails
          event={openEvent}
          calendar={data.calendars.find((c) => c.id === openEvent.calendar_id)}
          anchor={open!.anchor} root={root} compact={compact} saving={writes.saving} covered={!!writes.question}
          onReschedule={(when) => writes.reschedule(open!.key, when)}
          onNextWeek={() => writes.nextWeek(open!.key)}
          onEdit={() => actions.edit(open!.key)}
          onDelete={() => writes.remove(open!.key)}
          onClose={close}
        />
      )}
      {writes.editing && <EventEditor editing={writes.editing} calendars={data.calendars} writes={writes} />}
      {writes.question && <ScopeDialog question={writes.question} onAnswer={writes.answer} onCancel={writes.cancelQuestion} />}
      {picking && (
        <Dialog title="Calendars" onClose={() => setPicking(false)} actions={<PillButton variant="primary" onClick={() => setPicking(false)}>Done</PillButton>}>
          <CalendarList data={data} />
        </Dialog>
      )}
      {writes.notice && (
        <NoticeBar
          notice={writes.notice} canUndo={writes.canUndo} compact={compact}
          onUndo={() => void writes.undo()} onClose={writes.dismissNotice}
        />
      )}
    </div>
  );
}
