/** Labelled inputs of the editor and the details. Date and time use the browser's own pickers. */
import type { InputHTMLAttributes, ReactNode } from "react";
import { FOCUS } from "@/components/look/styles";
import { cn } from "@/lib/utils";

export const BOX = cn(
  "h-9 w-full min-w-0 rounded-[10px] border border-shell-border-strong bg-shell-bg-deep px-3 text-[14px] text-shell-text placeholder:text-shell-text-secondary max-md:h-11 max-md:text-[16px]",
  "[color-scheme:dark] [:root[data-scheme=light]_&]:[color-scheme:light]", FOCUS,
);

export function Field({ label, children, className }: { label: string; children: ReactNode; className?: string }) {
  return (
    <div role="group" aria-label={label} className={cn("flex min-w-0 flex-col gap-1", className)}>
      <span aria-hidden="true" className="text-[12px] font-bold text-shell-text-secondary">{label}</span>
      {children}
    </div>
  );
}

export function Input({ label, className, ...rest }: InputHTMLAttributes<HTMLInputElement> & { label: string }) {
  return <input aria-label={label} className={cn(BOX, className)} {...rest} />;
}

export function Problem({ children }: { children: string }) {
  return children ? <p role="alert" className="m-0 text-[13px] text-shell-danger [overflow-wrap:anywhere]">{children}</p> : null;
}
