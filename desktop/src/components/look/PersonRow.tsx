import { useId, type ButtonHTMLAttributes, type CSSProperties } from "react";
import type { LucideIcon } from "lucide-react";
import { cn } from "@/lib/utils";
import { Avatar } from "./Avatar";
import { FOCUS_INSET, LABEL_ON_CHOSEN, MOTION } from "./styles";
import { hueVar, type Tone } from "./tone";

export interface RowLabel {
  text: string;
  tone: Tone;
}

export interface PersonRowProps extends Omit<ButtonHTMLAttributes<HTMLButtonElement>, "id" | "name" | "color"> {
  /** The agent's or person's id (colour of the avatar). Not a DOM id. */
  id: string;
  name: string;
  status?: string;
  time?: string;
  newCount?: number;
  dot?: boolean;
  /** The status asks something of the reader. */
  attention?: boolean;
  /** The status says something is wrong. */
  problem?: boolean;
  labels?: RowLabel[];
  selected?: boolean;
  offline?: boolean;
  color?: string;
  picture?: string;
  icon?: LucideIcon;
  person?: boolean;
}

/** One person or agent in a list. A button: Return, Space and a click choose it. */
export function PersonRow({
  id, name, status, time, newCount = 0, dot, attention, problem, labels = [], selected, offline,
  color, picture, icon, person, disabled, className, "aria-describedby": described, ...rest
}: PersonRowProps) {
  const descId = useId();
  const quiet = offline || disabled;
  const marked = newCount > 0 || dot;
  const description = [
    status, time, labels.map((l) => l.text).join(", "),
    newCount > 0 ? `${newCount} new` : dot ? "new" : "",
    offline ? "offline" : "",
  ].filter(Boolean).join(", ");

  return (
    <button
      type="button"
      {...rest}
      disabled={disabled}
      aria-label={name}
      aria-describedby={described ? `${described} ${descId}` : descId}
      aria-current={selected ? "true" : undefined}
      className={cn(
        "flex w-full min-w-0 shrink-0 items-center gap-3 rounded-[14px] px-2.5 py-2 text-left max-md:py-2.5",
        selected ? "bg-accent-soft" : "enabled:hover:bg-shell-surface-hover enabled:active:bg-shell-surface-active",
        "disabled:cursor-default disabled:opacity-55",
        FOCUS_INSET, MOTION, className,
      )}
    >
      <Avatar id={id} name={name} size="row" color={color} picture={picture} icon={icon} person={person} offline={quiet} />
      <span aria-hidden="true" className="flex min-w-0 flex-1 flex-col gap-px">
        <span className="flex h-5 items-center gap-2">
          <span className={cn(
            "min-w-0 shrink truncate text-sm font-semibold leading-5 max-md:text-[15px]",
            quiet ? "text-shell-text/70" : "text-shell-text",
          )}>
            {name}
          </span>
          {/* a label that does not fit wraps out of sight whole, never cut */}
          <span className="-ml-2 flex h-4 min-w-0 flex-1 basis-0 flex-wrap gap-x-2 overflow-hidden">
            {/* holds the first line, so even the first label can wrap away */}
            <span className="h-4 w-0" />
            {labels.map((l) => (
              <span key={l.text}
                className={cn("flex items-center gap-[5px] whitespace-nowrap text-[11px] font-semibold leading-4",
                  selected ? LABEL_ON_CHOSEN : "text-(--tone)")}
                style={{ "--tone": hueVar(l.tone) } as CSSProperties}>
                <span className="size-[7px] rounded-full bg-current" />
                {l.text}
              </span>
            ))}
          </span>
          {time && <span className="shrink-0 text-xs font-medium tabular-nums text-shell-text/70">{time}</span>}
        </span>
        <span className="flex h-[18px] items-center gap-2">
          <span className={cn(
            "min-w-0 flex-1 truncate text-[13px] leading-[18px]",
            (problem || attention || newCount > 0) && "font-semibold",
            quiet ? "text-shell-text/70"
              : problem ? "text-shell-danger"
              : attention ? "text-accent-strong"
              : newCount > 0 ? "text-shell-text"
              : "text-shell-text/70",
          )}>
            {status}
          </span>
          {marked && (
            <span
              data-testid="person-mark"
              className={cn(
                "shrink-0 rounded-full bg-accent text-on-accent",
                newCount > 0 ? "h-[18px] min-w-[18px] px-1 text-center text-[11px] font-bold leading-[18px]" : "size-2",
              )}
            >
              {newCount > 99 ? "99+" : newCount > 0 ? newCount : null}
            </span>
          )}
        </span>
      </span>
      <span id={descId} hidden>{description}</span>
    </button>
  );
}
