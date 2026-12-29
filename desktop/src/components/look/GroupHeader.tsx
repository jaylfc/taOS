import { ChevronDown } from "lucide-react";
import { cn } from "@/lib/utils";
import { FOCUS_INSET, MOTION } from "./styles";
import { hueVar, type Tone } from "./tone";

export interface GroupHeaderProps {
  title: string;
  count?: number;
  /** The group's colour. Without one the name is in the quiet text colour. */
  tone?: Tone;
  open: boolean;
  onOpenChange?: (open: boolean) => void;
  /** Id of the list this opens and closes. */
  controls?: string;
  className?: string;
}

/** The head of a group in a list. The owner hides the rows when it is closed. */
export function GroupHeader({ title, count, tone, open, onOpenChange, controls, className }: GroupHeaderProps) {
  return (
    <h3 className={cn("m-0 shrink-0", className)}>
      <button
        type="button"
        aria-label={count === undefined ? title : `${title}, ${count}`}
        aria-expanded={open}
        aria-controls={controls}
        onClick={() => onOpenChange?.(!open)}
        className={cn(
          "flex h-7 w-full items-center gap-2 rounded-lg px-2.5 text-left max-md:h-11",
          "hover:bg-shell-surface-hover active:bg-shell-surface-active",
          FOCUS_INSET, MOTION,
        )}
      >
        <ChevronDown
          aria-hidden="true"
          size={14}
          strokeWidth={2.2}
          className={cn(
            "shrink-0 text-shell-text-secondary transition-transform duration-150 motion-reduce:transition-none",
            !open && "-rotate-90",
          )}
        />
        <span
          className="min-w-0 flex-1 truncate text-[13px] font-semibold leading-[18px] text-shell-text-secondary"
          style={tone ? { color: hueVar(tone) } : undefined}
        >
          {title}
        </span>
        {count !== undefined && (
          <span className="text-xs font-medium tabular-nums text-shell-text-secondary">{count}</span>
        )}
      </button>
    </h3>
  );
}
