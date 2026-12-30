import { MoreHorizontal } from "lucide-react";
import { Button } from "@/components/ui";
import { useMenu } from "@/components/look";
import type { MenuItem } from "@/components/ContextMenu";
import { useDragSource } from "@/shell/dnd/use-drag-source";
import { getFileIcon, formatSize, formatDate, isImage, fileUrl, isAgentLocation, agentSlug, isProjectLocation } from "./files-utils";
import type { FileEntry } from "./files-utils";
import { ReviewBadge } from "./review-badge";
import { useOpenGesture } from "./use-open-gesture";

export interface FileRowProps {
  f: FileEntry;
  location: "workspace" | string;
  currentPath: string;
  openFile: (file: FileEntry) => void;
  canReadAndDelete: boolean;
  askDelete: (file: FileEntry) => void;
  menuItems: (file: FileEntry) => MenuItem[];
  isCut: boolean;
  reviewState: string | null;
  onDocReviewClick?: () => void;
  isMobile?: boolean;
}

export function FileRow({ f, location, currentPath, openFile, menuItems, isCut, reviewState, onDocReviewClick, isMobile }: FileRowProps) {
  const Icon = getFileIcon(f.name, f.is_dir);
  const relPath = f.path || (currentPath ? `${currentPath}/${f.name}` : f.name);

  let vfsPath: string | null = null;
  if (location === "workspace") {
    vfsPath = `/workspaces/user/${relPath}`;
  } else if (isAgentLocation(location)) {
    vfsPath = `/workspaces/agent/${agentSlug(location)}/${relPath}`;
  }

  const dragEnabled = !!vfsPath && !f.is_dir;
  const { dragHandlers } = useDragSource({
    payload: {
      kind: "file",
      path: vfsPath ?? "",
      mime_type: "application/octet-stream",
      size: f.size ?? 0,
      name: f.name,
    },
    disabled: !dragEnabled,
    htmlMirror: dragEnabled && vfsPath ? { "text/plain": vfsPath } : undefined,
  });

  const menu = useMenu(() => menuItems(f));
  const gesture = useOpenGesture(f, openFile, isMobile);
  // the menu of the row, opened under its "More" button
  const openMore = (e: React.MouseEvent<HTMLElement>) => {
    e.stopPropagation();
    const button = e.currentTarget;
    const box = button.getBoundingClientRect();
    button.dispatchEvent(new MouseEvent("contextmenu", { bubbles: true, cancelable: true, clientX: box.left, clientY: box.bottom }));
  };
  const url = fileUrl(location, f.path || f.name);
  const imgUrl = !f.is_dir && isImage(f.name) ? url : null;

  if (isMobile) {
    return (
      <>
        <div
          data-file-row
          {...menu.bind}
          className={`flex items-center gap-3 px-3 py-2 min-h-11 bg-shell-bg hover:bg-shell-surface-hover transition-colors ${isCut ? "opacity-50" : ""}`}
          {...dragHandlers}
        >
          <button
            type="button"
            {...gesture}
            className="flex items-center gap-3 min-w-0 flex-1 text-left"
            aria-label={f.is_dir ? `Open folder ${f.name}` : `File ${f.name}`}
          >
            {imgUrl ? (
              <img
                src={imgUrl}
                alt=""
                loading="lazy"
                decoding="async"
                className="w-9 h-9 rounded object-cover border border-shell-border shrink-0"
                onError={(e) => { e.currentTarget.style.display = "none"; }}
              />
            ) : (
              <Icon size={20} className={f.is_dir ? "text-accent shrink-0" : "text-shell-text-secondary shrink-0"} />
            )}
            <span className="min-w-0 flex-1">
              <span className="block truncate text-sm text-shell-text">{f.name}</span>
              <span className="block truncate text-[11px] text-shell-text-secondary">
                {f.is_dir ? "Folder" : formatSize(f.size)} · {formatDate(f.modified)}
              </span>
            </span>
          </button>
          {!f.is_dir && isProjectLocation(location) && (
            <ReviewBadge state={reviewState} onClick={onDocReviewClick} />
          )}
          <Button
            variant="ghost"
            size="icon"
            onClick={openMore}
            className="h-11 w-11 shrink-0"
            aria-label={`More actions for ${f.name}`}
            title="More"
          >
            <MoreHorizontal size={18} />
          </Button>
        </div>
        {menu.node}
      </>
    );
  }

  return (
    <>
    <tr
      key={f.path || f.name}
      data-file-row
      {...menu.bind}
      className={`border-b border-shell-border hover:bg-shell-surface-hover transition-colors group ${isCut ? "opacity-50" : ""}`}
      {...dragHandlers}
    >
      <td className="max-w-0 w-full px-3 py-2">
        <button
          type="button"
          {...gesture}
          className="flex min-h-9 w-full min-w-0 items-center gap-2 text-left"
          aria-label={f.is_dir ? `Open folder ${f.name}` : `File ${f.name}`}
        >
          {imgUrl ? (
            <img
              src={imgUrl}
              alt=""
              loading="lazy"
              decoding="async"
              className="w-6 h-6 rounded object-cover border border-shell-border shrink-0"
              onError={(e) => { e.currentTarget.style.display = "none"; }}
            />
          ) : (
            <Icon size={16} className={f.is_dir ? "text-accent shrink-0" : "text-shell-text-secondary shrink-0"} />
          )}
          <span className="truncate">{f.name}</span>
        </button>
      </td>
      <td className="px-3 py-2 whitespace-nowrap text-shell-text-secondary">
        {f.is_dir ? "—" : formatSize(f.size)}
      </td>
      <td className="px-3 py-2 whitespace-nowrap text-shell-text-secondary">
        {formatDate(f.modified)}
      </td>
      {isProjectLocation(location) && (
        <td className="px-3 py-2">
          {!f.is_dir && <ReviewBadge state={reviewState} onClick={onDocReviewClick} />}
        </td>
      )}
      <td className="px-3 py-2">
        <div className="flex items-center gap-1">
          <Button
            variant="ghost"
            size="icon"
            onClick={openMore}
            className="h-9 w-9 opacity-0 transition-all focus-visible:opacity-100 group-hover:opacity-100 max-md:opacity-100"
            aria-label={`More actions for ${f.name}`}
            title="More"
          >
            <MoreHorizontal size={14} />
          </Button>
        </div>
      </td>
    </tr>
    {menu.node}
    </>
  );
}
