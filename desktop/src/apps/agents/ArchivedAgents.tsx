import { useState } from "react";
import { Trash2, RotateCcw, ChevronRight, Archive } from "lucide-react";
import { resolveAgentEmoji } from "@/lib/agent-emoji";
import { Avatar, PillButton, useMenu } from "@/components/look";
import { agentPicture } from "./agent-picture";
import { CARD, QUIET_TEXT } from "./look";
import { type ArchivedAgent } from "./types";

/* ------------------------------------------------------------------ */
/*  Archived agents helpers + panel                                    */
/* ------------------------------------------------------------------ */

function parseArchiveTimestamp(ts: string): Date | null {
  const m = /^(\d{4})(\d{2})(\d{2})T(\d{2})(\d{2})(\d{2})$/.exec(ts);
  if (!m) return null;
  return new Date(Date.UTC(+m[1]!, +m[2]! - 1, +m[3]!, +m[4]!, +m[5]!, +m[6]!));
}

function relativeTimeFromTs(ts: string): string {
  const d = parseArchiveTimestamp(ts);
  if (!d) return ts;
  const diff = Date.now() - d.getTime();
  const mins = Math.floor(diff / 60000);
  if (mins < 1) return "just now";
  if (mins < 60) return `${mins}m ago`;
  const hrs = Math.floor(mins / 60);
  if (hrs < 24) return `${hrs}h ago`;
  const days = Math.floor(hrs / 24);
  if (days < 7) return `${days}d ago`;
  return d.toLocaleDateString();
}

export function ArchivedAgentRow({
  entry,
  onRestore,
  onPurge,
}: {
  entry: ArchivedAgent;
  onRestore: (id: string, name: string) => void;
  onPurge: (id: string, name: string) => void;
}) {
  const displayName = entry.original?.display_name || entry.original?.name || entry.archived_slug;
  const emoji = resolveAgentEmoji(entry.original?.emoji, entry.original?.framework);
  const model = entry.original?.model;
  const menu = useMenu(() => [
    { label: "Restore", action: () => onRestore(entry.id, displayName) },
    { label: "Delete permanently", action: () => onPurge(entry.id, displayName) },
  ]);

  return (
    <div {...menu.bind} className={`${CARD} flex min-w-0 flex-wrap items-center gap-3 px-4 py-3`}>
      <div className="flex min-w-0 flex-[1_1_16rem] items-center gap-3">
        <Avatar id={entry.archived_slug} size={40} color={entry.original?.color || "#6b7280"} picture={agentPicture(emoji, entry.original?.framework)} />
        <div className="min-w-0">
          <p className="m-0 truncate text-[15px] font-semibold">{displayName}</p>
          <p className={`m-0 truncate text-xs ${QUIET_TEXT}`}>
            <span>archived {relativeTimeFromTs(entry.archived_at)}</span>
            {model && <> · <span>{model}</span></>}
          </p>
        </div>
      </div>
      <div className="flex flex-wrap gap-2">
        <PillButton icon={RotateCcw} accessibleName={`Restore ${displayName}`} title="Restore agent" onClick={() => onRestore(entry.id, displayName)}>
          Restore
        </PillButton>
        <PillButton icon={Trash2} danger accessibleName={`Permanently delete ${displayName}`} title="Delete permanently" onClick={() => onPurge(entry.id, displayName)}>
          Delete
        </PillButton>
      </div>
      {menu.node}
    </div>
  );
}

export function ArchivedAgentsPanel({
  archived,
  onRestore,
  onPurge,
  page = false,
}: {
  /** Shown as a page of its own: open, with no header of its own. */
  page?: boolean;
  archived: ArchivedAgent[];
  onRestore: (id: string, name: string) => void;
  onPurge: (id: string, name: string) => void;
}) {
  const [expanded, setExpanded] = useState(page);
  if (archived.length === 0) return page ? <p className="m-0 text-sm text-shell-text/70">Nothing is archived.</p> : null;
  return (
    <section className={page ? "" : "mt-4"} aria-label="Archived agents">
      {!page && (
      <button
        onClick={() => setExpanded(v => !v)}
        className="flex items-center gap-2 text-xs text-shell-text-secondary hover:text-shell-text transition-colors mb-2"
        aria-expanded={expanded}
        aria-controls="archived-agents-panel"
      >
        <ChevronRight size={14} className={`transition-transform ${expanded ? "rotate-90" : ""}`} />
        <Archive size={13} />
        Archived ({archived.length})
      </button>
      )}
      <div
        id="archived-agents-panel"
        className={`space-y-2 ${expanded ? "" : "hidden"}`}
      >
        {archived.map(entry => (
          <ArchivedAgentRow
            key={entry.id}
            entry={entry}
            onRestore={onRestore}
            onPurge={onPurge}
          />
        ))}
      </div>
    </section>
  );
}
