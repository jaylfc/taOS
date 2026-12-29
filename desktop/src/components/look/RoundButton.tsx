import { forwardRef, type ButtonHTMLAttributes } from "react";
import type { LucideIcon } from "lucide-react";
import { cn } from "@/lib/utils";
import { DISABLED, FOCUS, FOCUS_OFF_FILL, MOTION, PRESS, QUIET, SOLID } from "./styles";

export interface RoundButtonProps extends Omit<ButtonHTMLAttributes<HTMLButtonElement>, "children" | "aria-label" | "title"> {
  icon: LucideIcon;
  /** Required: the button has no words. It is the accessible name and the hover title. */
  label: string;
  primary?: boolean;
}

/** A round button with an icon only: 36 px, 44 on a phone. */
export const RoundButton = forwardRef<HTMLButtonElement, RoundButtonProps>(function RoundButton(
  { icon: Icon, label, primary, className, ...rest }, ref,
) {
  return (
    <button
      ref={ref}
      type="button"
      {...rest}
      aria-label={label}
      title={label}
      className={cn(
        "inline-flex size-9 shrink-0 items-center justify-center rounded-full max-md:size-11",
        primary ? SOLID : QUIET,
        primary ? FOCUS_OFF_FILL : FOCUS,
        MOTION, PRESS, DISABLED, className,
      )}
    >
      <Icon aria-hidden="true" size={17} strokeWidth={2} />
    </button>
  );
});
