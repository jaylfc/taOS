import { useId, type ReactNode } from "react";
import type { LucideIcon } from "lucide-react";
import { cn } from "@/lib/utils";
import { RoundButton } from "./RoundButton";
import { SearchField } from "./SearchField";

/** A round button comes with its name: one cannot be given without the other. */
type Action =
  | { actionIcon: LucideIcon; actionLabel: string; onAction: () => void }
  | { actionIcon?: undefined; actionLabel?: undefined; onAction?: undefined };
type Filter =
  | { filterIcon: LucideIcon; filterLabel: string; onFilter: () => void; filterActive?: boolean }
  | { filterIcon?: undefined; filterLabel?: undefined; onFilter?: undefined; filterActive?: undefined };

export type SideListProps = Action & Filter & {
  title: string;
  /** Search is shown when `onQueryChange` is given. */
  query?: string;
  onQueryChange?: (query: string) => void;
  searchLabel?: string;
  searchPlaceholder?: string;
  searchClearButtonClassName?: string;
  children?: ReactNode;
  className?: string;
};

/** The side column of an app: title, one round button, search, then the list.
 *  336 px wide; all of a phone. */
export function SideList({
  title, actionIcon, actionLabel, onAction, query = "", onQueryChange, searchLabel, searchPlaceholder, searchClearButtonClassName,
  filterIcon, filterLabel, onFilter, filterActive, children, className,
}: SideListProps) {
  const titleId = useId();
  return (
    <section
      aria-labelledby={titleId}
      className={cn("flex h-full w-[336px] shrink-0 flex-col gap-3.5 bg-shell-bg-deep p-3 max-md:w-full", className)}
    >
      <div className="flex min-h-9 items-center gap-2 pl-2.5 pr-0.5">
        <h2 id={titleId} className="m-0 min-w-0 flex-1 truncate text-[22px] font-bold leading-7 tracking-tight max-md:text-[30px] max-md:leading-[38px]">
          {title}
        </h2>
        {actionIcon && <RoundButton icon={actionIcon} label={actionLabel} onClick={onAction} />}
      </div>
      {onQueryChange && (
        <div className="flex items-center gap-2">
          <SearchField className="flex-1" value={query} onChange={onQueryChange}
            label={searchLabel ?? `Search ${title}`} placeholder={searchPlaceholder} clearButtonClassName={searchClearButtonClassName} />
          {filterIcon && (
            <RoundButton icon={filterIcon} label={filterLabel} onClick={onFilter}
              primary={filterActive} aria-pressed={!!filterActive} className="size-[38px]" />
          )}
        </div>
      )}
      <div className="flex min-h-0 flex-1 flex-col gap-0.5 overflow-y-auto">{children}</div>
    </section>
  );
}
