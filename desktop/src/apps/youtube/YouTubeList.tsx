import { Clock, Eye, HardDrive, PlayCircle } from "lucide-react";
import { useMenu } from "@/components/look";
import type { MenuItem } from "@/components/ContextMenu";
import type { KnowledgeItem } from "@/lib/knowledge";
import { formatTimestamp } from "@/lib/youtube";
import { channelOf, durationOf, formatDate, formatViews, getMeta, viewsOf } from "./shared";

export function VideoRow({
  item,
  selected,
  onOpen,
  onOpenYouTube,
  onDelete,
}: {
  item: KnowledgeItem;
  selected: boolean;
  onOpen: () => void;
  onOpenYouTube: () => void;
  onDelete: () => void;
}) {
  const menu = useMenu((): MenuItem[] => [
    { label: "Open", action: onOpen },
    { label: "Open on YouTube", action: onOpenYouTube },
    { label: "Delete", action: onDelete },
  ]);
  const meta = getMeta(item);
  const channel = channelOf(item);
  return (
    <li className="list-none" {...menu.bind}>
      <button
        type="button"
        aria-label={`Open ${item.title || "Untitled"}`}
        aria-current={selected ? "true" : undefined}
        onClick={onOpen}
        className={`flex w-full min-w-0 gap-3 rounded-[20px] bg-shell-surface p-3 text-left outline-none focus-visible:ring-2 focus-visible:ring-accent max-md:min-h-11 ${selected ? "ring-2 ring-accent" : "hover:bg-shell-surface-hover"}`}
      >
        <div className="flex h-16 w-28 shrink-0 items-center justify-center overflow-hidden rounded-[12px] bg-shell-bg-deep">
          {item.thumbnail ? (
            <img src={item.thumbnail} alt="" className="h-full w-full object-cover" loading="lazy" />
          ) : (
            <PlayCircle size={24} className="text-shell-text-secondary" aria-hidden="true" />
          )}
        </div>
        <div className="flex min-w-0 flex-1 flex-col gap-1">
          <p className="m-0 line-clamp-2 break-words text-sm font-semibold text-shell-text">{item.title || "Untitled"}</p>
          <div className="flex min-w-0 flex-wrap items-center gap-x-2 gap-y-1 text-[12px] text-shell-text-secondary">
            {channel && <span className="min-w-0 truncate">{channel}</span>}
            {meta && <span>{formatViews(viewsOf(item))} views</span>}
            {meta && <span className="inline-flex items-center gap-1"><Clock size={11} aria-hidden="true" />{formatTimestamp(durationOf(item))}</span>}
          </div>
          <div className="flex flex-wrap items-center gap-1.5">
            {item.categories.slice(0, 3).map((cat) => (
              <span key={cat} className="rounded-full bg-accent-soft px-2 py-0.5 text-[11px] text-shell-text">{cat}</span>
            ))}
            {item.media_path ? (
              <span className="inline-flex items-center gap-1 rounded-full bg-shell-surface-active px-2 py-0.5 text-[11px] text-shell-text-secondary">
                <HardDrive size={10} aria-hidden="true" />Downloaded
              </span>
            ) : null}
            {(item.monitor.current_interval ?? 0) > 0 && (
              <span className="inline-flex items-center gap-1 rounded-full bg-shell-surface-active px-2 py-0.5 text-[11px] text-shell-text-secondary">
                <Eye size={10} aria-hidden="true" />Monitored
              </span>
            )}
            <span className="ml-auto text-[11px] text-shell-text-secondary">{formatDate(item.created_at)}</span>
          </div>
        </div>
      </button>
      {menu.node}
    </li>
  );
}

export function ListEmpty({ search }: { search: string }) {
  return (
    <div className="flex flex-col items-center gap-2 rounded-[20px] bg-shell-bg-deep p-8 text-center text-sm text-shell-text-secondary" role="status">
      <PlayCircle size={32} aria-hidden="true" />
      <p className="m-0">{search ? "No results for your search" : "No YouTube videos in your library"}</p>
    </div>
  );
}
