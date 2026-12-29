import { cn } from "@/lib/utils";
import { FOCUS_INSET, MOTION } from "./styles";

export interface SegmentedProps<T extends string> {
  /** What is chosen here, for a screen reader. */
  label: string;
  options: ReadonlyArray<{ id: T; label: string; hint?: string }>;
  value: T | null;
  onPick: (id: T) => void;
  disabled?: boolean;
  className?: string;
}

/** A few words in one pill, one of them chosen: for a setting, where `PillTabs`
 *  is for the parts of a page. Scrolls sideways when there is no room. */
export function Segmented<T extends string>({ label, options, value, onPick, disabled, className }: SegmentedProps<T>) {
  return (
    <div
      role="group"
      aria-label={label}
      className={cn("flex w-fit max-w-full gap-1 overflow-x-auto rounded-full bg-shell-surface-active p-[3px] [scrollbar-width:none]", className)}
    >
      {options.map((o) => (
        <button
          key={o.id}
          type="button"
          aria-pressed={o.id === value}
          title={o.hint}
          disabled={disabled}
          onClick={() => onPick(o.id)}
          className={cn(
            "h-[30px] shrink-0 whitespace-nowrap rounded-full px-3.5 text-[13px] font-semibold disabled:cursor-default disabled:opacity-60 max-md:h-[38px] max-md:px-2.5",
            o.id === value ? "bg-shell-bg text-shell-text ring-1 ring-shell-border-strong" : "text-shell-text/70 enabled:hover:text-shell-text",
            FOCUS_INSET, MOTION,
          )}
        >
          {o.label}
        </button>
      ))}
    </div>
  );
}
