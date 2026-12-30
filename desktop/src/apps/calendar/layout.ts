/** Side by side for events that overlap; lanes for all-day bars. Ported from the native app. */
export interface Span {
  from: number;
  to: number;
  column: number;
  columns: number;
}

const byStart = (spans: Span[]) =>
  spans.map((_, i) => i).sort((a, b) => spans[a]!.from - spans[b]!.from || spans[b]!.to - spans[a]!.to);

export function layoutColumns(spans: Span[], shortest: number): void {
  let ends: number[] = []; // per column of the current group, where it is free again
  let group: number[] = [];
  let groupEnd = -1;
  const close = () => {
    for (const i of group) spans[i]!.columns = ends.length;
    group = [];
    ends = [];
  };
  for (const i of byStart(spans)) {
    const s = spans[i]!;
    const to = Math.max(s.to, s.from + shortest);
    if (s.from >= groupEnd) close();
    let column = 0;
    while (column < ends.length && ends[column]! > s.from + 1e-9) column++;
    ends[column] = to;
    s.column = column;
    group.push(i);
    groupEnd = Math.max(groupEnd, to);
  }
  close();
}

export function layoutLanes(spans: Span[]): number {
  const ends: number[] = [];
  for (const i of byStart(spans)) {
    const s = spans[i]!;
    let lane = 0;
    while (lane < ends.length && ends[lane]! > s.from) lane++;
    ends[lane] = s.to;
    s.column = lane;
  }
  return ends.length;
}
