import { MoreHorizontal } from "lucide-react";
import { useMenu } from "@/components/look";
import type { ProjectTask } from "@/lib/projects";

const PILL = "min-h-8 rounded-full bg-shell-surface-active px-3.5 font-semibold disabled:opacity-45 max-md:min-h-11";

/** One row of the task list. Its menu offers what its buttons do. */
export function TaskRow({ task: t, onClaim, canClaim, onRelease, onClose }: {
  task: ProjectTask;
  onClaim?: () => void;
  canClaim: boolean;
  onRelease?: () => void;
  onClose?: () => void;
}) {
  const menu = useMenu(() => [
    ...(onClaim && canClaim ? [{ label: "Claim", action: onClaim }] : []),
    ...(onRelease ? [{ label: "Release", action: onRelease }] : []),
    ...(onClose ? [{ label: "Close", action: onClose }] : []),
    ...(navigator.clipboard ? [{ label: "Copy card number", action: () => void navigator.clipboard.writeText(t.id) }] : []),
  ]);
  // with no button to focus, the keyboard cannot reach the menu: give it one
  const bare = !(onClaim && canClaim) && !onRelease && !onClose && !!navigator.clipboard;
  return (
    <li {...menu.bind} className="flex min-h-14 flex-col gap-2 py-2.5 md:flex-row md:items-center md:justify-between md:gap-4">
      {menu.node}
      <div className="min-w-0 flex-1">
        <div className="truncate text-sm" title={t.title}>{t.title}</div>
        <div className="truncate text-xs text-shell-text/70">
          {t.id}
          {t.claimed_by ? ` · claimed by ${t.claimed_by}` : ""}
          {t.closed_at ? ` · closed` : ""}
        </div>
      </div>
      <div className="flex flex-wrap gap-2 text-xs md:flex-nowrap">
        {onClaim && (
          <button type="button" disabled={!canClaim} onClick={onClaim} className={PILL}>Claim</button>
        )}
        {onRelease && <button type="button" onClick={onRelease} className={PILL}>Release</button>}
        {onClose && (
          <button type="button" onClick={onClose} className={`${PILL} !bg-accent text-on-accent`}>Close</button>
        )}
        {bare && (
          <button
            type="button"
            aria-haspopup="menu"
            aria-label={`Actions for ${t.title}`}
            onClick={menu.bind.onContextMenu}
            className="flex size-8 items-center justify-center rounded-full bg-shell-surface-active max-md:size-11"
          >
            <MoreHorizontal aria-hidden="true" size={16} />
          </button>
        )}
      </div>
    </li>
  );
}
