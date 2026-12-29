import { forwardRef, type ButtonHTMLAttributes } from "react";
import type { LucideIcon } from "lucide-react";
import { cn } from "@/lib/utils";
import { DISABLED, FOCUS, FOCUS_OFF_FILL, MOTION, PRESS, QUIET, SOLID } from "./styles";

export interface PillButtonProps extends ButtonHTMLAttributes<HTMLButtonElement> {
  /** "tint" (the quiet default) or "primary" (the accent). */
  variant?: "tint" | "primary";
  /** Words in the danger colour, for an action that takes something away. */
  danger?: boolean;
  icon?: LucideIcon;
  /** A fuller name than the words, when they need context. */
  accessibleName?: string;
}

/** The rounded action: 36 px high, 44 on a phone. */
export const PillButton = forwardRef<HTMLButtonElement, PillButtonProps>(function PillButton(
  { variant = "tint", danger, icon: Icon, accessibleName, className, children, ...rest }, ref,
) {
  return (
    <button
      ref={ref}
      type="button"
      aria-label={accessibleName}
      {...rest}
      className={cn(
        "inline-flex h-9 min-w-[72px] shrink-0 items-center justify-center gap-[7px] whitespace-nowrap rounded-full px-[15px] text-[13px] font-semibold max-md:h-11",
        Icon && "px-3.5",
        variant === "primary" ? SOLID : QUIET,
        danger && variant !== "primary" && "text-shell-danger",
        variant === "primary" ? FOCUS_OFF_FILL : FOCUS,
        MOTION, PRESS, DISABLED, className,
      )}
    >
      {Icon && <Icon aria-hidden="true" size={16} strokeWidth={2} />}
      {children}
    </button>
  );
});
