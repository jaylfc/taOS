import type { Notification } from "@/stores/notification-store";
import { cn } from "@/lib/utils";
import { LEVEL_COLORS, formatTime, sourceName } from "./history-utils";

/** When it came and from where, and how serious it is where that matters. */
export function MetaLine({ n, level }: { n: Notification; level?: boolean }) {
  return (
    <span className="mt-1 flex min-w-0 items-center gap-1.5 text-xs text-shell-text/70">
      <time dateTime={new Date(n.timestamp).toISOString()} title={new Date(n.timestamp).toLocaleString()} className="shrink-0">
        {formatTime(n.timestamp)}
      </time>
      {level && (
        <>
          <span aria-hidden="true">·</span>
          <span className={cn("shrink-0", LEVEL_COLORS[n.level])}>{n.level}</span>
        </>
      )}
      <span aria-hidden="true">·</span>
      <span className="truncate">{sourceName(n.source)}</span>
    </span>
  );
}
