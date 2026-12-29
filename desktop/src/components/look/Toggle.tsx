import type { ButtonHTMLAttributes } from "react";
import { cn } from "@/lib/utils";
import { DISABLED, FOCUS_OFF_FILL, MOTION } from "./styles";

export interface ToggleProps extends Omit<ButtonHTMLAttributes<HTMLButtonElement>, "onChange" | "role" | "children"> {
  /** What it turns on and off, for a screen reader. */
  label: string;
  checked: boolean;
  onChange: (checked: boolean) => void;
}

/** The on/off switch: 46 x 28, with a 44 px target on a phone. */
export function Toggle({ label, checked, onChange, className, ...rest }: ToggleProps) {
  return (
    <button
      type="button"
      {...rest}
      role="switch"
      aria-checked={checked}
      aria-label={label}
      onClick={() => onChange(!checked)}
      className={cn(
        "relative h-7 w-[46px] shrink-0 rounded-full p-1 max-md:before:absolute max-md:before:-inset-2 max-md:before:content-['']",
        checked ? "bg-accent" : "bg-shell-surface-active ring-1 ring-inset ring-shell-text/50",
        FOCUS_OFF_FILL, MOTION, DISABLED, className,
      )}
    >
      <span
        aria-hidden="true"
        className={cn("block size-5 rounded-full", checked ? "translate-x-[18px] bg-on-accent" : "bg-shell-text/70", MOTION)}
      />
    </button>
  );
}
