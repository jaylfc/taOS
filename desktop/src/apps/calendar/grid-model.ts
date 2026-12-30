/** Where everything sits in the day and week grid. */
import { layoutColumns, layoutLanes, type Span } from "./layout";
import { afterDayOf, endOf, firstDayOf, itemOf, startOf, type Item } from "./model";
import { addDays, dayStart, daysBetween, hasRow, rowPos, rowsFor, type HourRow } from "./time";
import type { Calendar, CalEvent } from "./types";

export interface Block extends Item {
  /** Its name on screen: one event has a block on each day it touches. */
  seg: string;
  column: number;
  top: number;
  length: number;
  lane: number;
  lanes: number;
  /** It began before this day, or goes on after it. */
  before: boolean;
  after: boolean;
}

export interface Bar extends Item {
  column: number;
  span: number;
  lane: number;
}

export interface Grid {
  columns: string[];
  rows: HourRow[];
  /** Rows of a column that are no hour of that day (the clocks change). */
  missing: number[][];
  blocks: Block[];
  bars: Bar[];
  lanes: number;
  /** A fresh grid starts at 8, or one hour above the first event when that is earlier. */
  firstRow: number;
}

export function buildGrid(columns: string[], events: CalEvent[], calendars: Calendar[]): Grid {
  const rows = rowsFor(columns);
  const blocks: Block[] = [];
  let earliest = -1;
  columns.forEach((day, column) => {
    const from = dayStart(day);
    const to = dayStart(addDays(day, 1));
    const spans: Span[] = [];
    const mine: Block[] = [];
    for (const e of events) {
      if (e.all_day) continue;
      const s = startOf(e);
      const t = endOf(e);
      if (s >= to || (t <= from && !(s === t && s >= from))) continue;
      const span = { from: rowPos(day, Math.max(s, from), rows), to: rowPos(day, Math.min(t, to), rows), column: 0, columns: 1 };
      spans.push(span);
      const item = itemOf(e, day, calendars);
      const before = s < from;
      mine.push({
        ...item,
        seg: before ? `${item.key}+${day.replace(/-/g, "")}` : item.key,
        column, before, after: t > to,
        top: span.from, length: span.to - span.from, lane: 0, lanes: 1,
      });
      if (!before && (earliest < 0 || span.from < earliest)) earliest = span.from;
    }
    layoutColumns(spans, 0.5);
    mine.forEach((block, i) => blocks.push({ ...block, lane: spans[i]!.column, lanes: spans[i]!.columns }));
  });

  const bars: Bar[] = [];
  const barSpans: Span[] = [];
  for (const e of events) {
    if (!e.all_day) continue;
    const from = Math.max(0, daysBetween(columns[0]!, firstDayOf(e)));
    const to = Math.min(columns.length, daysBetween(columns[0]!, afterDayOf(e)));
    if (to <= from) continue;
    barSpans.push({ from, to, column: 0, columns: 1 });
    bars.push({ ...itemOf(e, columns[from]!, calendars), column: from, span: to - from, lane: 0 });
  }
  const lanes = layoutLanes(barSpans);
  bars.forEach((bar, i) => (bar.lane = barSpans[i]!.column));

  return {
    columns,
    rows,
    missing: columns.map((day) => rows.flatMap((row, i) => (hasRow(day, row) ? [] : [i]))),
    blocks,
    bars,
    lanes,
    firstRow: Math.max(0, Math.min(8, earliest < 0 ? 8 : Math.floor(earliest) - 1)),
  };
}
