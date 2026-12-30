import { useRef, type CSSProperties, type KeyboardEvent } from "react";
import { FOCUS_INSET } from "@/components/look/styles";
import { cn } from "@/lib/utils";
import type { Block } from "./grid-model";
import { CARD, toneStyle, useEventMenu, type Actions } from "./parts";
import type { useDrag } from "./use-drag";

interface Props {
  block: Block;
  rowHeight: number;
  selected: boolean;
  narrow: boolean;
  actions: Actions;
  drag: ReturnType<typeof useDrag>;
  onMove: (key: string, days: number, rows: number) => void;
  onResize: (key: string, rows: number) => void;
}

export function EventBlock({ block, rowHeight, selected, narrow, actions, drag, onMove, onResize }: Props) {
  const menu = useEventMenu(block.key, actions);
  const finger = useRef(false);
  const moving = drag.drag?.seg === block.seg && drag.drag.moved ? drag.drag : null;
  const top = (block.top + (moving?.mode === "move" ? moving.rows : 0)) * rowHeight;
  const length = block.length + (moving?.mode === "resize" ? moving.rows : 0);
  const height = Math.max(22, length * rowHeight - 2);
  const width = 100 / block.lanes;

  const onKeyDown = (e: KeyboardEvent<HTMLButtonElement>) => {
    const up = e.key === "ArrowUp" ? -0.25 : e.key === "ArrowDown" ? 0.25 : 0;
    const across = e.key === "ArrowLeft" ? -1 : e.key === "ArrowRight" ? 1 : 0;
    if (e.altKey && e.shiftKey && up) onResize(block.key, up);
    else if (e.altKey && up) onMove(block.key, 0, up);
    else if (e.altKey && across) onMove(block.key, across, 0);
    else if (e.key === "Delete" || e.key === "Backspace") actions.remove(block.key);
    else if (e.key === "Enter" || e.key === " ") actions.open(block.key, e.currentTarget);
    else return;
    e.preventDefault();
    e.stopPropagation();
  };

  return (
    <div
      {...menu.bind}
      className={cn("absolute", moving && "z-20 opacity-90 shadow-lg")}
      style={{
        top,
        height,
        left: `calc(${block.lane * width}% + 2px)`,
        width: `calc(${width}% - 4px)`,
        transform: moving?.days ? `translateX(${moving.days * block.lanes * 100}%)` : undefined,
      } as CSSProperties}
    >
      <button
        type="button"
        data-testid={`cal-event-${block.seg}`}
        aria-label={block.name}
        aria-pressed={selected}
        aria-keyshortcuts="Alt+ArrowUp Alt+ArrowDown Alt+ArrowLeft Alt+ArrowRight Alt+Shift+ArrowDown Delete"
        onKeyDown={onKeyDown}
        // a mouse opens through the drag; a finger, a screen reader or a program through the click
        onClick={(e) => { if (e.detail === 0 || finger.current) actions.open(block.key, e.currentTarget); }}
        onPointerDown={(e) => { finger.current = e.pointerType === "touch"; drag.start(block, "move")(e); }}
        onPointerMove={drag.move}
        onPointerUp={drag.end}
        onPointerCancel={drag.cancel}
        onDoubleClick={(e) => e.stopPropagation()}
        style={toneStyle(block.tone, selected ? 38 : 22)}
        className={cn(
          "relative flex h-full w-full flex-col items-start justify-start overflow-hidden rounded-[10px] py-1 pl-2.5 pr-0.5 text-left text-shell-text",
          CARD, selected && "ring-2 ring-[var(--tone)]", FOCUS_INSET,
        )}
      >
        <span aria-hidden="true" className="absolute inset-y-1 left-[3px] w-[3px] rounded-full bg-[var(--tone)]" />
        {height >= 40 && !(narrow && block.lanes > 1) && (
          <span className="w-full truncate text-[11px] tabular-nums text-shell-text-secondary">
            {narrow || block.lanes > 1 ? block.time.split(" - ")[0] : block.time}
          </span>
        )}
        <span className={cn("w-full text-[12px] font-bold leading-tight", height >= 56 ? "line-clamp-2 break-words" : "truncate")}>
          {block.title}
        </span>
        {block.person && height >= 62 && <span className="w-full truncate text-[11px] text-shell-text-secondary">{block.person}</span>}
      </button>
      {!block.after && (
        <div
          aria-hidden="true"
          data-testid={`cal-resize-${block.seg}`}
          onPointerDown={drag.start(block, "resize")}
          onPointerMove={drag.move}
          onPointerUp={drag.end}
          onPointerCancel={drag.cancel}
          className="absolute inset-x-0 bottom-0 cursor-ns-resize pointer-coarse:hidden"
          style={{ height: Math.min(8, height / 3) }}
        />
      )}
      {menu.node}
    </div>
  );
}
