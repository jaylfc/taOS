/** Small things the Calendar's views share: tones, menus, chips and agenda cards. */
import { CalendarPlus, Eye, Pencil, SkipForward, Trash2 } from "lucide-react";
import type { CSSProperties, ReactNode } from "react";
import { FOCUS_INSET, MOTION } from "@/components/look/styles";
import { hueVar, type Tone } from "@/components/look/tone";
import { useMenu } from "@/components/look/use-menu";
import { cn } from "@/lib/utils";
import { showTime, clock } from "./time";
import type { Item } from "./model";
import { startOf } from "./model";

export interface Actions {
  open: (key: string, anchor: HTMLElement | null) => void;
  edit: (key: string) => void;
  nextWeek: (key: string) => void;
  remove: (key: string) => void;
  /** A new event on *day*, at the instant *at* when the grid was pointed at. */
  create: (day?: string, at?: number) => void;
}

export const toneStyle = (tone: Tone, mix = 20): CSSProperties =>
  ({
    "--tone": hueVar(tone),
    backgroundColor: `color-mix(in srgb, var(--tone) ${mix}%, var(--color-shell-bg))`,
  }) as CSSProperties;

export const CARD = "border border-[color-mix(in_srgb,var(--tone)_35%,transparent)]";

export function SideLabel({ children }: { children: ReactNode }) {
  return <h3 className="m-0 px-1 text-[12px] font-bold uppercase text-shell-text-secondary">{children}</h3>;
}

/** Right-click, the menu key and a long press offer all an event can do. */
export function useEventMenu(key: string, actions: Actions, anchor?: () => HTMLElement | null) {
  return useMenu(() => [
    { id: "open", label: "Open", icon: <Eye size={14} />, action: () => actions.open(key, anchor?.() ?? null) },
    { id: "edit", label: "Edit", icon: <Pencil size={14} />, action: () => actions.edit(key) },
    { id: "next", label: "Move to next week", icon: <SkipForward size={14} />, action: () => actions.nextWeek(key) },
    { id: "delete", label: "Delete", icon: <Trash2 size={14} />, action: () => actions.remove(key) },
  ]);
}

export function useDayMenu(day: string, actions: Actions, openDay?: (day: string) => void, canCreate = true) {
  return useMenu(() => [
    ...(canCreate ? [{ id: "new", label: "New event", icon: <CalendarPlus size={14} />, action: () => actions.create(day) }] : []),
    ...(openDay ? [{ id: "day", label: "Open day", icon: <Eye size={14} />, action: () => openDay(day) }] : []),
  ]);
}

/** One line: an all-day bar, or an event in a month cell. */
export function EventChip({ item, filled, actions, className, style, testid }: {
  item: Item; filled: boolean; actions: Actions; className?: string; style?: CSSProperties; testid?: string;
}) {
  const menu = useEventMenu(item.key, actions);
  return (
    <div {...menu.bind} className={cn("@container", className)} style={style}>
      <button
        type="button"
        data-testid={testid ?? `cal-chip-${item.key}`}
        aria-label={item.name}
        onClick={(e) => { e.stopPropagation(); actions.open(item.key, e.currentTarget); }}
        onDoubleClick={(e) => e.stopPropagation()}
        style={filled ? toneStyle(item.tone, 26) : ({ "--tone": hueVar(item.tone) } as CSSProperties)}
        className={cn(
          "flex h-full w-full items-center gap-1.5 overflow-hidden rounded-md px-1.5 text-left text-[12px] text-shell-text",
          !filled && "hover:bg-shell-surface-hover", FOCUS_INSET, MOTION,
        )}
      >
        <span aria-hidden="true" className={cn("shrink-0 bg-[var(--tone)]", filled ? "h-3.5 w-[3px] rounded-full" : "size-[7px] rounded-full")} />
        <span className="min-w-0 flex-1 truncate font-semibold">{item.title}</span>
        {!filled && <span className="hidden shrink-0 tabular-nums text-shell-text-secondary @[7.5rem]:inline">{showTime(clock(startOf(item.event)))}</span>}
      </button>
      {menu.node}
    </div>
  );
}

export function AgendaCard({ item, actions, large }: { item: Item; actions: Actions; large?: boolean }) {
  const menu = useEventMenu(item.key, actions);
  const email = item.event.attendees?.[0]?.email;
  return (
    <div {...menu.bind}>
      <button
        type="button"
        data-testid={`cal-agenda-${item.key}`}
        aria-label={item.name}
        onClick={(e) => actions.open(item.key, e.currentTarget)}
        onKeyDown={(e) => { if (e.key === "Delete") actions.remove(item.key); }}
        style={{ "--tone": hueVar(item.tone) } as CSSProperties}
        className={cn(
          "relative flex w-full flex-col gap-0.5 overflow-hidden rounded-xl bg-shell-surface-active py-2 pl-4 pr-3 text-left hover:bg-shell-border-strong",
          large && "min-h-[72px] justify-center", FOCUS_INSET, MOTION,
        )}
      >
        <span aria-hidden="true" className="absolute inset-y-1.5 left-1 w-[3px] rounded-full bg-[var(--tone)]" />
        <span className="text-[12px] tabular-nums text-shell-text-secondary">{item.time}</span>
        <span className={cn("line-clamp-2 font-semibold text-shell-text [overflow-wrap:anywhere]", large ? "text-[15px]" : "text-[13px]")}>
          {item.title}
        </span>
        {item.person && (
          <span className="truncate text-[12px] text-shell-text-secondary">
            {large && email && email !== item.person ? `${item.person} · ${email}` : item.person}
          </span>
        )}
      </button>
      {menu.node}
    </div>
  );
}
