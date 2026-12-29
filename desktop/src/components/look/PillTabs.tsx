import { useEffect, useId, useRef, type KeyboardEvent } from "react";
import { cn } from "@/lib/utils";
import { FOCUS_INSET, MOTION } from "./styles";

export interface PillTabItem {
  id: string;
  label: string;
  /** Id of the panel this tab shows. */
  panelId?: string;
}

export interface PillTabsProps {
  /** Base of the tab ids (`<id>-tab-<tab id>`), for a panel's aria-labelledby. */
  id?: string;
  /** Name of the tab bar. */
  label: string;
  tabs: ReadonlyArray<PillTabItem>;
  active: string;
  onSelect: (id: string) => void;
  className?: string;
}

/** The pill-shaped tab bar. Left, Right, Home and End move and choose; it
 *  scrolls sideways when there is no room. */
export function PillTabs({ id, label, tabs, active, onSelect, className }: PillTabsProps) {
  const own = useId();
  const base = id ?? own;
  const list = useRef<HTMLDivElement>(null);
  const current = Math.max(0, tabs.findIndex((t) => t.id === active));

  // only the bar scrolls: scrollIntoView would also move the page under it
  const reveal = (index: number) => {
    const box = list.current;
    const tab = box?.children[index] as HTMLElement | undefined;
    if (!tab || !box) return;
    const end = tab.offsetLeft + tab.offsetWidth;
    if (tab.offsetLeft < box.scrollLeft) box.scrollLeft = tab.offsetLeft;
    else if (end > box.scrollLeft + box.clientWidth) box.scrollLeft = end - box.clientWidth;
  };
  // the words, not the array: a parent that rebuilds the same tabs must not move a bar scrolled by hand
  const shape = JSON.stringify(tabs.map((t) => [t.id, t.label]));
  useEffect(() => reveal(current), [current, shape]);

  const move = (e: KeyboardEvent<HTMLButtonElement>, from: number) => {
    const n = tabs.length;
    const to = e.key === "ArrowRight" ? (from + 1) % n
      : e.key === "ArrowLeft" ? (from - 1 + n) % n
      : e.key === "Home" ? 0
      : e.key === "End" ? n - 1
      : -1;
    if (to < 0) return;
    e.preventDefault();
    (list.current?.children[to] as HTMLButtonElement | undefined)?.focus({ preventScroll: true });
    reveal(to);
    onSelect(tabs[to]!.id);
  };

  return (
    <div className={cn("max-w-full shrink-0 self-start rounded-full bg-shell-surface-active p-[3px]", className)}>
      <div ref={list} role="tablist" aria-label={label} className="relative flex gap-1 overflow-x-auto rounded-full [scrollbar-width:none]">
        {tabs.map((t, i) => (
          <button
            key={t.id}
            type="button"
            role="tab"
            id={`${base}-tab-${t.id}`}
            aria-selected={t.id === active}
            aria-controls={t.panelId}
            tabIndex={i === current ? 0 : -1}
            onClick={() => onSelect(t.id)}
            onKeyDown={(e) => move(e, i)}
            className={cn(
              "h-[30px] shrink-0 whitespace-nowrap rounded-full px-3.5 text-[13px] font-semibold max-md:h-[38px]",
              t.id === active ? "bg-shell-bg text-shell-text ring-1 ring-inset ring-shell-border-strong" : "text-shell-text/70 hover:text-shell-text",
              FOCUS_INSET, MOTION,
            )}
          >
            {t.label}
          </button>
        ))}
      </div>
    </div>
  );
}
