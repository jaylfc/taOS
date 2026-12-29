import { Children, type ReactNode } from "react";
import { cn } from "@/lib/utils";

export interface GroupCardProps {
  /** Name of the group for a screen reader. */
  label?: string;
  /** One child per row. */
  children: ReactNode;
  className?: string;
}

/** A filled rounded group whose rows are separated by a hairline. */
export function GroupCard({ label, children, className }: GroupCardProps) {
  return (
    <div
      role="list"
      aria-label={label}
      className={cn("w-full shrink-0 divide-y divide-shell-border rounded-[20px] bg-shell-surface px-[18px] py-0.5", className)}
    >
      {Children.toArray(children).map((row, i) => (
        <div role="listitem" key={(row as { key?: string }).key ?? i} className="flex min-h-14 items-center gap-3.5 py-[9px]">
          {row}
        </div>
      ))}
    </div>
  );
}
