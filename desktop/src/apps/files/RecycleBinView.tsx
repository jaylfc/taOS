import { AlertCircle, Bot, Folder, HardDrive, Images, Recycle, RefreshCw, RotateCcw, Trash2 } from "lucide-react";
import { Button } from "@/components/ui";
import { GroupCard } from "@/components/look";
import { formatDate } from "./files-utils";
import type { Trash, TrashGroup, TrashItem } from "./use-trash";

const ICONS = { mine: HardDrive, folder: Folder, photos: Images, agent: Bot };

function sectionName(g: TrashGroup): string {
  if (g.kind === "mine") return "Trashed items from your workspace";
  if (g.kind === "agent") return `Recycle bin items for agent ${g.label}`;
  return `Trashed items from ${g.label}`;
}

function TrashRow({ item, busy, onRestore, onPurge }: {
  item: TrashItem;
  busy: boolean;
  onRestore: () => void;
  onPurge?: () => void;
}) {
  const cut = item.path.replace(/\/+$/, "").lastIndexOf("/");
  const folder = cut > 0 ? item.path.slice(0, cut) : "";
  return (
    <>
      <div className="min-w-0 flex-1" title={item.path}>
        <div className="truncate text-sm text-shell-text">{item.path.slice(cut + 1)}</div>
        <div className="mt-0.5 flex min-w-0 items-center gap-1.5 text-xs text-shell-text-secondary">
          {folder && <><span className="truncate">{folder}</span><span aria-hidden="true">·</span></>}
          <span className="shrink-0">{formatDate(Math.floor(new Date(item.deletedAt).getTime() / 1000))}</span>
        </div>
      </div>
      <div className="flex shrink-0 items-center gap-1">
        <Button variant="ghost" size="icon" className="h-11 w-11" disabled={busy} onClick={onRestore} aria-label={`Restore ${item.path}`} title="Restore">
          <RotateCcw size={14} aria-hidden="true" />
        </Button>
        {onPurge && (
          <Button variant="ghost" size="icon" className="h-11 w-11 hover:bg-shell-danger/15 hover:text-shell-danger" disabled={busy} onClick={onPurge} aria-label={`Permanently delete ${item.path}`} title="Delete permanently">
            <Trash2 size={14} aria-hidden="true" />
          </Button>
        )}
      </div>
    </>
  );
}

/** What was deleted, one group per bin. */
export function RecycleBinView({ trash, isMobile, onAskPurge, onAskEmpty }: {
  trash: Trash;
  isMobile: boolean;
  onAskPurge: (group: TrashGroup, item: TrashItem) => void;
  onAskEmpty: (count: number) => void;
}) {
  const { groups, loading, errors } = trash;
  return (
    <div className="flex h-full w-full min-w-0 flex-col">
      <div className="flex shrink-0 items-center gap-2 border-b border-shell-border px-4 py-2">
        {/* on a phone the page above already bears the name */}
        {!isMobile && <span className="min-w-0 truncate text-sm font-medium">Recycle Bin</span>}
        <Button variant="ghost" size="icon" onClick={() => void trash.refresh()} className="ml-auto h-11 w-11" aria-label="Refresh recycle bin">
          <RefreshCw size={14} className={loading ? "animate-spin motion-reduce:animate-none" : ""} aria-hidden="true" />
        </Button>
      </div>

      {errors.length > 0 && (
        <div className="mx-3 mt-2 flex items-center gap-2 rounded-lg bg-shell-danger/10 px-3 py-2 text-xs text-shell-danger" role="alert">
          <AlertCircle size={14} className="shrink-0" aria-hidden="true" />
          <span className="flex-1">{errors.join(" ")}</span>
          <button type="button" onClick={() => void trash.refresh()} className="shrink-0 rounded px-2 py-1 underline underline-offset-2">Try again</button>
          <button type="button" onClick={trash.dismissErrors} className="shrink-0 rounded px-2 py-1 hover:opacity-80" aria-label="Dismiss error">&times;</button>
        </div>
      )}

      <div className="flex-1 space-y-4 overflow-auto p-3 max-md:pb-8">
        {groups.length === 0 && loading && (
          <div className="flex h-full items-center justify-center text-shell-text-tertiary" role="status" aria-label="Loading">
            <RefreshCw size={20} className="animate-spin motion-reduce:animate-none" aria-hidden="true" />
          </div>
        )}
        {groups.length === 0 && !loading && errors.length === 0 && (
          <div className="flex h-full flex-col items-center justify-center gap-2 py-12 text-center text-shell-text-secondary">
            <Recycle size={40} className="opacity-30" aria-hidden="true" />
            <span className="text-sm">Recycle bin is empty. Deleted files land here automatically.</span>
          </div>
        )}
        {groups.map((g) => {
          const Icon = ICONS[g.kind];
          return (
            <section key={g.key} aria-label={sectionName(g)}>
              <div className="mb-1 flex min-h-9 items-center gap-2 px-2.5 text-shell-text-secondary">
                <Icon size={14} className="shrink-0" aria-hidden="true" />
                <h3 className="m-0 min-w-0 truncate text-[13px] font-semibold">{g.label}</h3>
                <span className="text-xs tabular-nums">{g.items.length}</span>
                {g.kind === "mine" && (
                  <Button variant="ghost" size="sm" onClick={() => onAskEmpty(g.items.length)} disabled={trash.busy.has("mine")} className="ml-auto h-11 shrink-0 text-xs hover:text-shell-danger md:h-8">
                    Empty Trash
                  </Button>
                )}
              </div>
              <GroupCard label={g.label}>
                {g.items.map((item) => (
                  <TrashRow
                    key={item.id}
                    item={item}
                    busy={trash.busy.has(`${g.key}/${item.id}`)}
                    onRestore={() => void trash.restore(g, item)}
                    onPurge={g.kind === "photos" ? undefined : () => onAskPurge(g, item)}
                  />
                ))}
              </GroupCard>
            </section>
          );
        })}
      </div>
    </div>
  );
}
