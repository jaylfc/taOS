import { forwardRef, type ButtonHTMLAttributes } from "react";
import type { LucideIcon } from "lucide-react";
import { cn } from "@/lib/utils";
import { FOCUS_INSET, MOTION } from "./styles";

export interface SideItemProps extends Omit<ButtonHTMLAttributes<HTMLButtonElement>, "children"> {
  icon: LucideIcon;
  label: string;
  /** How many things are behind the row. Left out when not known. */
  count?: number;
  selected?: boolean;
}

/** One section in a side column: icon, name and, when known, a count. 36 px, 44 on a phone. */
export const SideItem = forwardRef<HTMLButtonElement, SideItemProps>(function SideItem(
  { icon: Icon, label, count, selected, className, ...rest }, ref,
) {
  return (
    <button
      ref={ref}
      type="button"
      {...rest}
      aria-label={label}
      aria-description={count ? `${count} items` : undefined}
      aria-current={selected ? "page" : undefined}
      className={cn(
        "flex h-9 w-full shrink-0 items-center gap-[11px] rounded-xl px-2.5 text-left text-sm text-shell-text max-md:h-11",
        selected ? "bg-accent-soft font-semibold" : "font-medium hover:bg-shell-surface-hover",
        FOCUS_INSET, MOTION, className,
      )}
    >
      <Icon aria-hidden="true" size={19} strokeWidth={1.8} className={cn("shrink-0", selected ? "text-accent-strong" : "text-shell-text/70")} />
      <span aria-hidden="true" className="min-w-0 flex-1 truncate">{label}</span>
      {!!count && <span aria-hidden="true" className="text-xs font-medium tabular-nums text-shell-text/70">{count}</span>}
    </button>
  );
});
