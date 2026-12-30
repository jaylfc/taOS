import { ListChecks } from "lucide-react";
import { useMenu } from "@/components/look";
import { cn } from "@/lib/utils";
import { relativeTime } from "./dateUtils";

export interface TodoListRowProps {
  list: {
    id: string;
    title: string;
    updated_at: number;
  };
  selected: boolean;
  onSelect: () => void;
}

export function TodoListRow({ list, selected, onSelect }: TodoListRowProps) {
  const menu = useMenu(() => [{ label: "Open", action: onSelect }]);
  return (
    <li className="group relative" {...menu.bind}>
      <button
        type="button"
        aria-label={list.title}
        aria-current={selected ? "true" : undefined}
        onClick={onSelect}
        className={cn(
          "flex w-full min-w-0 items-center gap-3 rounded-[14px] px-2.5 py-2 text-left max-md:min-h-11 max-md:py-2.5",
          selected ? "bg-accent-soft" : "hover:bg-shell-surface-hover",
        )}
      >
        <ListChecks size={16} className="shrink-0 text-shell-text/70" aria-hidden="true" />
        <span className="flex min-w-0 flex-1 flex-col">
          <span className="truncate text-sm font-semibold max-md:text-[15px]">{list.title}</span>
          <span className="truncate text-[13px] text-shell-text/70">Changed {relativeTime(list.updated_at)}</span>
        </span>
      </button>
      {menu.node}
    </li>
  );
}
