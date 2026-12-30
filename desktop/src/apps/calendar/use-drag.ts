/** Moving and resizing events with a mouse or pen, in quarter hours. A finger scrolls instead. */
import { useEffect, useRef, useState, type PointerEvent, type RefObject } from "react";
import type { Block } from "./grid-model";

export interface Drag {
  key: string;
  seg: string;
  mode: "move" | "resize";
  days: number;
  rows: number;
  moved: boolean;
}

const snap = (rows: number) => Math.round(rows * 4) / 4;

export function useDrag(opts: {
  grid: RefObject<HTMLElement | null>;
  rowHeight: number;
  columns: number;
  onClick: (key: string, el: HTMLElement) => void;
  onMove: (key: string, days: number, rows: number) => void;
  onResize: (key: string, rows: number) => void;
}) {
  const [drag, setDrag] = useState<Drag | null>(null);
  const state = useRef<{ x: number; y: number; block: Block; drag: Drag; el: HTMLElement } | null>(null);
  const latest = useRef(opts);
  latest.current = opts;

  const cancel = () => {
    state.current = null;
    setDrag(null);
  };
  useEffect(() => {
    if (!drag) return;
    const onKey = (e: KeyboardEvent) => {
      if (e.key !== "Escape") return;
      e.stopPropagation();
      cancel();
    };
    document.addEventListener("keydown", onKey, true);
    return () => document.removeEventListener("keydown", onKey, true);
  }, [drag]);

  const start = (block: Block, mode: Drag["mode"]) => (e: PointerEvent<HTMLElement>) => {
    if (e.button !== 0 || e.pointerType === "touch") return;
    e.stopPropagation();
    const el = e.currentTarget;
    el.setPointerCapture?.(e.pointerId);
    const next: Drag = { key: block.key, seg: block.seg, mode, days: 0, rows: 0, moved: false };
    state.current = { x: e.clientX, y: e.clientY, block, drag: next, el };
    setDrag(next);
  };

  const move = (e: PointerEvent<HTMLElement>) => {
    const s = state.current;
    if (!s) return;
    const { grid, rowHeight, columns } = latest.current;
    const dx = e.clientX - s.x;
    const dy = e.clientY - s.y;
    if (!s.drag.moved && Math.abs(dx) < 6 && Math.abs(dy) < 6) return;
    const width = ((grid.current?.clientWidth ?? 0) - 64) / columns;
    const { top, length, column } = s.block;
    const next: Drag = { ...s.drag, moved: true };
    if (next.mode === "resize") {
      next.rows = snap(top + length + dy / rowHeight) - (top + length);
    } else {
      next.days = width > 0 ? Math.max(-column, Math.min(columns - 1 - column, Math.round(dx / width))) : 0;
      next.rows = Math.abs(dy) < rowHeight / 8 ? 0 : snap(top + dy / rowHeight) - top;
    }
    s.drag = next;
    setDrag(next);
  };

  const end = () => {
    const s = state.current;
    cancel();
    if (!s) return;
    const { drag: d, el } = s;
    if (!d.moved) {
      if (d.mode === "move") latest.current.onClick(d.key, el);
    } else if (d.mode === "resize") latest.current.onResize(d.key, d.rows);
    else latest.current.onMove(d.key, d.days, d.rows);
  };

  return { drag, start, move, end, cancel };
}
