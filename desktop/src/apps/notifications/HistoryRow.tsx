import type { Notification } from "@/stores/notification-store";
import { useMenu } from "@/components/look";
import { MetaLine } from "./MetaLine";

/** One past notification. Requests stay read-only here: only the inbox answers them. */
export function HistoryRow({
  n,
  expanded,
  onToggle,
}: {
  n: Notification;
  expanded: boolean;
  onToggle: (id: string) => void;
}) {
  const bodyId = `${n.id}-body`;
  const menu = useMenu(() => [
    { label: expanded ? "Collapse" : "Expand", action: () => onToggle(n.id) },
  ]);
  return (
    <li>
      <button
        type="button"
        onClick={() => onToggle(n.id)}
        aria-expanded={expanded}
        aria-controls={n.body ? bodyId : undefined}
        className="flex w-full items-start gap-3 px-4 py-3 text-left outline-none hover:bg-shell-surface-hover focus-visible:ring-2 focus-visible:ring-inset focus-visible:ring-accent"
        {...menu.bind}
      >
        <span className="mt-1.5 flex size-2 shrink-0">
          {!n.read && <span role="img" aria-label="unread" className="size-2 rounded-full bg-accent" />}
        </span>
        <span className="block min-w-0 flex-1">
          <span className="flex items-baseline gap-2">
            <span className={`min-w-0 break-words text-sm font-medium text-shell-text ${expanded ? "" : "line-clamp-2"}`}>{n.title}</span>
            {n.archived && <span className="shrink-0 text-xs text-shell-text/70">archived</span>}
          </span>
          {n.body && (
            <span
              id={bodyId}
              className={`mt-0.5 whitespace-pre-wrap break-words text-[13px] text-shell-text/70 ${expanded ? "block" : "line-clamp-2"}`}
            >
              {n.body}
            </span>
          )}
          <MetaLine n={n} level />
        </span>
      </button>
      {menu.node}
    </li>
  );
}
