import { useId, useState, type ReactNode } from "react";
import { ChevronDown, ChevronUp } from "lucide-react";
import { cn } from "@/lib/utils";
import { MUTED } from "./parts";
import { copyItem, type Menu } from "./use-menu";

export interface MeterProps {
  title: string;
  detail?: string;
  /** More to say, opened on demand. */
  note?: ReactNode;
  value?: string;
  sub?: string;
  chart?: ReactNode;
  /** Said where the chart would be when there is nothing to draw. */
  message?: string;
  legend?: string[];
  extra?: ReactNode;
  card?: boolean;
  /** Another machine than the controller: there are no past readings to draw,
   *  its name goes into the names for screen readers, and no value is "Not known". */
  device?: string;
  menu: Menu;
}

/** One part of the machine: name and detail, a small chart, one big number. */
export function MeterLine({ title, detail, note, value, sub, chart, message, legend, extra, card, device, menu }: MeterProps) {
  const [open, setOpen] = useState(false);
  const noteId = useId();
  const shown = value || (device ? "Not known" : "");
  const Title = device ? "h3" : "h2";
  const items = () => [
    ...(note ? [{ label: open ? "Show less" : "Show more", action: () => setOpen((o) => !o) }] : []),
    ...copyItem("Copy reading", [device && `${title} on ${device}`, !device && title, shown, detail, sub].filter(Boolean).join(", ")),
  ];
  // without a note there is no button inside to reach the menu from
  const reachable = !note && items().length > 0;
  const name = (
    <span className={cn("font-semibold", card ? "text-[15px]" : "text-sm")}>{title}</span>
  );
  return (
    <section
      aria-label={device ? `${title} on ${device}` : title}
      tabIndex={reachable ? 0 : undefined}
      {...menu.bind(items)}
      className={cn(
        reachable && "outline-none focus-visible:ring-2 focus-visible:ring-inset focus-visible:ring-accent",
        card
          ? "rounded-[22px] bg-shell-surface px-4 py-3.5"
          : "border-t border-shell-border py-3 first:border-t-0",
      )}
    >
      <div className={cn("flex items-center", card ? "flex-wrap gap-3" : "gap-4 @3xl:gap-7")}>
        <div className={cn("min-w-0", card || device ? "flex-1" : "w-28 shrink-0 @2xl:w-52")}>
          <Title className="m-0">
            {note ? (
              <button
                type="button"
                aria-expanded={open}
                aria-controls={noteId}
                onClick={() => setOpen((o) => !o)}
                className="flex min-h-6 items-center gap-1 rounded-md text-left outline-none focus-visible:ring-2 focus-visible:ring-accent max-md:-my-2.5 max-md:min-h-11"
              >
                {name}
                {open ? <ChevronUp aria-hidden="true" size={12} /> : <ChevronDown aria-hidden="true" size={12} />}
              </button>
            ) : name}
          </Title>
          {detail && <div className={cn("text-[13px] leading-[18px] [overflow-wrap:anywhere]", MUTED)}>{detail}</div>}
          {legend && !device && (
            <div aria-hidden="true" className={cn("flex flex-wrap items-center gap-x-3 text-xs", MUTED)}>
              {legend.map((word, i) => (
                <span key={word} className="flex items-center gap-1.5">
                  <i className={cn("size-2 rounded-full", i ? "bg-(--color-shell-hue-purple)" : "bg-(--color-shell-hue-blue)")} />
                  {word}
                </span>
              ))}
            </div>
          )}
        </div>
        {device ? extra : (
          <div className={cn("flex min-w-0 items-center gap-5", card ? "order-last w-full" : "flex-1")}>
            {message ? <p className={cn("m-0 min-w-0 flex-1 text-[13px]", MUTED)}>{message}</p> : chart}
            {extra}
          </div>
        )}
        <div className={cn("shrink-0 text-right", !card && !device && "w-24 @2xl:w-28")}>
          {value && <div className="whitespace-nowrap text-lg font-semibold tabular-nums tracking-tight @2xl:text-xl">{value}</div>}
          {!value && shown && <div className={cn("text-[13px]", MUTED)}>{shown}</div>}
          {sub && <div className={cn("text-xs tabular-nums", MUTED)}>{sub}</div>}
        </div>
      </div>
      {note && open && (
        <div id={noteId} className={cn("pt-2 text-[13px] [overflow-wrap:anywhere]", MUTED)}>{note}</div>
      )}
    </section>
  );
}
