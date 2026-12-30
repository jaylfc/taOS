/** Day and week: all-day bars on top, the hours below. */
import { useEffect, useLayoutEffect, useRef, useState } from "react";
import { FOCUS_INSET } from "@/components/look/styles";
import { cn } from "@/lib/utils";
import { EventBlock } from "./EventBlock";
import type { Grid } from "./grid-model";
import { hourLabel } from "./model";
import { EventChip, useDayMenu, type Actions } from "./parts";
import { dateOf, dayName, instantAt, rowPos, WEEKDAYS } from "./time";
import { useDrag } from "./use-drag";

interface Props {
  grid: Grid;
  today: string;
  selected: string;
  marked: string;
  now: number;
  openKey: string;
  ready: boolean;
  actions: Actions;
  canCreate?: boolean;
  onSelect: (day: string) => void;
  onOpenDay: (day: string) => void;
  onDismiss: () => void;
  onMove: (key: string, days: number, rows: number) => void;
  onResize: (key: string, rows: number) => void;
}

const GUTTER = "w-16 shrink-0";

function Head({ day, today, selected, actions, canCreate, onSelect, onOpenDay }: Pick<Props, "today" | "selected" | "actions" | "canCreate" | "onSelect" | "onOpenDay"> & { day: string }) {
  const menu = useDayMenu(day, actions, onOpenDay, canCreate !== false);
  const d = dateOf(day);
  return (
    <div {...menu.bind} role="columnheader" aria-label={dayName(day)} className="min-w-0 flex-1">
      <button
        type="button"
        aria-label={`Select ${dayName(day)}`}
        onClick={() => onSelect(day)}
        onDoubleClick={() => onOpenDay(day)}
        className={cn("flex h-14 w-full flex-col items-center justify-center gap-0.5 rounded-lg", FOCUS_INSET)}
      >
        <span className={cn("text-[11px] font-bold", day === today ? "text-accent" : "text-shell-text-secondary")}>
          {WEEKDAYS[d.getDay()]!.slice(0, 3)}
        </span>
        <span className={cn(
          "flex size-7 items-center justify-center rounded-full text-[14px] font-bold tabular-nums",
          day === today ? "bg-accent text-on-accent" : day === selected && "ring-1 ring-shell-text/60",
        )}>
          {d.getDate()}
        </span>
      </button>
      {menu.node}
    </div>
  );
}

export function TimeGrid(props: Props) {
  const { grid, today, selected, marked, now, openKey, ready, actions, onDismiss } = props;
  const scroll = useRef<HTMLDivElement>(null);
  const body = useRef<HTMLDivElement>(null);
  const [height, setHeight] = useState(0);
  const [narrow, setNarrow] = useState(false);
  const rowHeight = Math.max(52, Math.floor(height / 10));
  const count = grid.columns.length;
  const drag = useDrag({
    grid: body, rowHeight, columns: count,
    onClick: (key, el) => actions.open(key, el), onMove: props.onMove, onResize: props.onResize,
  });

  useLayoutEffect(() => {
    const el = scroll.current;
    if (!el || typeof ResizeObserver === "undefined") return;
    const watch = new ResizeObserver(() => {
      setHeight(el.clientHeight);
      setNarrow((el.clientWidth - 64) / count < 110);
    });
    watch.observe(el);
    return () => watch.disconnect();
  }, [count]);

  // placed once for each range: at eight, or above the first event when that is earlier
  const placed = useRef("");
  useEffect(() => {
    const key = `${grid.columns[0]}:${count}:${rowHeight}`;
    if (!ready || placed.current === key || !scroll.current) return;
    placed.current = key;
    scroll.current.scrollTop = grid.firstRow * rowHeight - 8;
  }, [grid, count, rowHeight, ready]);

  const at = (day: string, y: number) => instantAt(day, Math.floor((y / rowHeight) * 2) / 2, grid.rows);
  const nowColumn = grid.columns.indexOf(today);

  return (
    <div role="group" aria-label={count === 1 ? "Day" : "Week"} className="flex min-h-0 min-w-0 flex-1 flex-col">
      <div role="row" className="flex pr-2">
        <div className={GUTTER} />
        {grid.columns.map((day) => <Head key={day} day={day} {...props} />)}
      </div>
      {grid.lanes > 0 && (
        <div className="flex max-h-32 overflow-y-auto pb-1 pr-2">
          <div className={cn(GUTTER, "pl-3 pt-1 text-[11px] text-shell-text-secondary")}>all day</div>
          <div className="relative flex-1" style={{ height: grid.lanes * 26 }}>
            {grid.bars.map((bar) => (
              <EventChip
                key={bar.key} item={bar} filled actions={actions} testid={`cal-allday-${bar.key}`}
                className="absolute h-6"
                style={{
                  top: bar.lane * 26,
                  left: `calc(${(bar.column / count) * 100}% + 2px)`,
                  width: `calc(${(bar.span / count) * 100}% - 4px)`,
                }}
              />
            ))}
          </div>
        </div>
      )}
      <div className="border-t border-shell-border" />
      <div ref={scroll} data-testid="cal-grid" className="min-h-0 flex-1 overflow-y-auto overflow-x-hidden pr-2">
        <div ref={body} className="relative flex" style={{ height: grid.rows.length * rowHeight }}>
          <div aria-hidden="true" className={cn(GUTTER, "relative")}>
            {grid.rows.map((row, i) => (
              <span key={i} className="absolute right-2 text-[11px] tabular-nums text-shell-text-secondary" style={{ top: i === 0 ? 2 : i * rowHeight - 7 }}>
                {hourLabel(row.hour)}
              </span>
            ))}
          </div>
          {grid.columns.map((day, column) => (
            <div
              key={day}
              data-testid={`cal-column-${day}`}
              onClick={(e) => { if (e.target === e.currentTarget) onDismiss(); }}
                onDoubleClick={(e) => {
                  if (e.target !== e.currentTarget) return;
                  if (props.canCreate === false) return;
                  actions.create(day, at(day, e.clientY - e.currentTarget.getBoundingClientRect().top));
                }}
              className={cn(
                "relative min-w-0 flex-1 border-l border-shell-border",
                count > 1 && (day === marked || (day === selected && day !== today)) && "bg-shell-text/[0.025]",
              )}
              style={{ backgroundImage: `repeating-linear-gradient(to bottom, var(--color-shell-border) 0 1px, transparent 1px ${rowHeight}px)` }}
            >
              {grid.missing[column]!.map((row) => (
                <div
                  key={row}
                  role="note"
                  aria-label={`The clocks change: this hour does not exist on ${dayName(day)}`}
                  className="absolute inset-x-0 bg-shell-surface-active/60"
                  style={{ top: row * rowHeight + 1, height: rowHeight - 1 }}
                />
              ))}
              {grid.blocks.filter((b) => b.column === column).map((block) => (
                <EventBlock
                  key={block.seg} block={block} rowHeight={rowHeight} narrow={narrow} actions={actions}
                  selected={openKey === block.key} drag={drag} onMove={props.onMove} onResize={props.onResize}
                />
              ))}
              {column === nowColumn && (
                <div
                  aria-hidden="true"
                  data-testid="cal-now"
                  className="pointer-events-none absolute inset-x-0 z-10 h-0.5 bg-shell-danger"
                  style={{ top: rowPos(day, now, grid.rows) * rowHeight }}
                >
                  <span className="absolute -left-1 -top-[3px] size-2 rounded-full bg-shell-danger" />
                </div>
              )}
            </div>
          ))}
        </div>
      </div>
    </div>
  );
}
