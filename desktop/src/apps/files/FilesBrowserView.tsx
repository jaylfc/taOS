import { ArrowLeft, ChevronRight, Folder, Upload, RefreshCw, AlertCircle, Trash2 } from "lucide-react";
import { Button, Card, Toolbar, ToolbarGroup, ToolbarSpacer } from "@/components/ui";
import { useMenu } from "@/components/look";
import type { FilesClipboard } from "./use-files-menus";
import type { MenuItem } from "@/components/ContextMenu";
import { useOpenGesture } from "./use-open-gesture";
import { FileRow } from "./FileListRow";
import { ReviewBadge } from "./review-badge";
import { formatSize, getFileIcon, isImage, isProjectLocation, fileUrl } from "./files-utils";
import type { FileEntry } from "./files-utils";

function FileGridItem(props: {
  f: FileEntry;
  location: string;
  currentPath: string;
  openFile: (file: FileEntry) => void;
  canReadAndDelete: boolean;
  isCut: boolean;
  menuItems: (file: FileEntry) => MenuItem[];
  askDelete: (file: FileEntry) => void;
  onCycleDocReview: (docPath: string, current: string | null) => void;
  reviewState: string | null;
  isMobile: boolean;
}) {
  const { f, location, openFile, isMobile, canReadAndDelete, isCut, menuItems, askDelete, onCycleDocReview, reviewState } = props;
  const Icon = getFileIcon(f.name, f.is_dir);
  const menu = useMenu(() => menuItems(f));
  const gesture = useOpenGesture(f, openFile, isMobile);
  const url = fileUrl(location, f.path || f.name);
  return (
    <>
    <Card
      data-file-card
      {...menu.bind}
      className={`group relative bg-transparent border-transparent hover:bg-shell-surface hover:border-shell-border transition-colors ${isCut ? "opacity-50" : ""}`}
    >
      <button
        type="button"
        {...gesture}
        className="flex flex-col items-center gap-2 p-3 text-center w-full rounded-xl"
        aria-label={f.is_dir ? `Open folder ${f.name}` : `File ${f.name}`}
      >
        {!f.is_dir && isImage(f.name) && url ? (
          <div className="w-16 h-16 rounded-lg overflow-hidden bg-shell-surface border border-shell-border flex items-center justify-center">
            <img src={url ?? undefined} alt={f.name} loading="lazy" decoding="async" className="w-full h-full object-cover"
              onError={(e) => { const target = e.currentTarget; target.style.display = "none"; const fallback = target.nextElementSibling as HTMLElement | null; if (fallback) fallback.style.display = "block"; }} />
            <Icon size={36} className="text-shell-text-secondary hidden" />
          </div>
        ) : (
          <Icon size={36} className={f.is_dir ? "text-accent" : "text-shell-text-secondary"} />
        )}
        <span className="text-xs truncate w-full leading-tight" title={f.name}>{f.name}</span>
        {!f.is_dir && <span className="text-[11px] text-shell-text-secondary">{formatSize(f.size)}</span>}
      </button>
      {/* beside the button, not in it: it is a button of its own */}
      {!f.is_dir && isProjectLocation(location) && (
        <div className="flex justify-center pb-2 empty:hidden">
          <ReviewBadge state={reviewState} onClick={() => onCycleDocReview(f.path || f.name, reviewState)} />
        </div>
      )}
      {canReadAndDelete && (
        <button
          type="button"
          onClick={(e) => { e.stopPropagation(); askDelete(f); }}
          className="absolute top-1.5 right-1.5 rounded-md p-1 text-shell-text-tertiary opacity-0 transition-all hover:bg-shell-danger/15 hover:text-shell-danger focus-visible:opacity-100 group-hover:opacity-100 max-md:opacity-100 max-md:h-11 max-md:w-11 max-md:flex max-md:items-center max-md:justify-center"
          aria-label={`Delete ${f.name}`}
          title="Delete"
        >
          <Trash2 size={12} />
        </button>
      )}
    </Card>
    {menu.node}
    </>
  );
}

export function FilesBrowserView(props: {
  isMobile: boolean;
  location: string;
  locationTitle: string;
  currentPath: string;
  pathSegments: string[];
  navigateTo: (path: string) => void;
  goUp: () => void;
  sortedFiles: FileEntry[];
  loading: boolean;
  uploading: boolean;
  error: string | null;
  setError: (v: string | null) => void;
  notice: string | null;
  onDismissNotice: () => void;
  onOpenRecycle: () => void;
  dragging: boolean;
  viewMode: "grid" | "list";
  canReadAndDelete: boolean;
  canUpload: boolean;
  clipboard: FilesClipboard | null;
  reviewStates: Record<string, string | null>;
  toolbarActions: React.ReactNode;
  onDragEnter: (e: React.DragEvent) => void;
  onDragLeave: (e: React.DragEvent) => void;
  onDragOver: (e: React.DragEvent) => void;
  onDrop: (e: React.DragEvent) => void;
  emptyMenuItems: () => MenuItem[];
  fileMenuItems: (file: FileEntry) => MenuItem[];
  openFile: (file: FileEntry) => void;
  askDelete: (file: FileEntry) => void;
  onCycleDocReview: (docPath: string, current: string | null) => void;
  onRetry: () => void;
}) {
  const p = props;
  const emptyMenu = useMenu(p.emptyMenuItems);
  const showPath = p.currentPath.length > 0;
  return (
    <div className="w-full h-full flex flex-col min-w-0">
      {!p.isMobile && (
        <Toolbar className="shrink-0">
          <div className="flex items-center gap-1 min-w-0 overflow-hidden">
            {p.currentPath && (
              <Button variant="ghost" size="icon" onClick={p.goUp} className="h-11 w-11 shrink-0 md:h-8 md:w-8" aria-label="Go up one directory">
                <ArrowLeft size={16} />
              </Button>
            )}
            {showPath ? (
              <nav className="flex items-center gap-1 text-xs min-w-0 flex-1 overflow-hidden" aria-label="File path">
                <Button variant="ghost" size="sm" onClick={() => p.navigateTo("")} className="h-7 px-2 shrink-0">
                  {p.locationTitle}
                </Button>
                {p.pathSegments.map((seg, i) => {
                  const segPath = p.pathSegments.slice(0, i + 1).join("/");
                  const isLast = i === p.pathSegments.length - 1;
                  return (
                    <span key={segPath} className="flex items-center gap-1 min-w-0">
                      <ChevronRight size={12} className="text-shell-text-tertiary shrink-0" />
                      <Button variant="ghost" size="sm" onClick={() => p.navigateTo(segPath)} className={`h-11 px-2 truncate md:h-7 ${isLast ? "text-shell-text font-medium" : ""}`}>
                        {seg}
                      </Button>
                    </span>
                  );
                })}
              </nav>
            ) : (
              <span className="text-xs font-medium text-shell-text truncate px-2">{p.locationTitle}</span>
            )}
          </div>
          <ToolbarSpacer />
          <ToolbarGroup className="shrink-0">{p.toolbarActions}</ToolbarGroup>
        </Toolbar>
      )}

      {p.isMobile && (
        <div className="shrink-0 border-b border-shell-border">
          {showPath && (
            <div className="flex items-center gap-1 px-3 py-2">
              <Button variant="ghost" size="icon" onClick={p.goUp} className="h-11 w-11 shrink-0" aria-label="Go up one directory">
                <ArrowLeft size={16} />
              </Button>
              <nav className="flex items-center gap-1 text-xs min-w-0 flex-1 overflow-x-auto" aria-label="File path">
                <Button variant="ghost" size="sm" onClick={() => p.navigateTo("")} className="h-11 px-2 shrink-0">
                  {p.locationTitle}
                </Button>
                {p.pathSegments.map((seg, i) => {
                  const segPath = p.pathSegments.slice(0, i + 1).join("/");
                  const isLast = i === p.pathSegments.length - 1;
                  return (
                    <span key={segPath} className="flex items-center gap-1 shrink-0">
                      <ChevronRight size={12} className="text-shell-text-tertiary shrink-0" aria-hidden="true" />
                      <Button variant="ghost" size="sm" onClick={() => p.navigateTo(segPath)} className={`h-11 px-2 shrink-0 ${isLast ? "text-shell-text font-medium" : ""}`}>
                        {seg}
                      </Button>
                    </span>
                  );
                })}
              </nav>
            </div>
          )}
          <div className="flex items-center gap-1 px-3 py-2 overflow-x-auto">{p.toolbarActions}</div>
        </div>
      )}

      {p.error && (
        <div className="mx-3 mt-2 flex items-center gap-2 px-3 py-2 rounded-lg bg-shell-danger/10 text-shell-danger text-xs" role="alert">
          <AlertCircle size={14} className="shrink-0" aria-hidden="true" />
          <span className="flex-1">{p.error}</span>
          <button onClick={p.onRetry} className="shrink-0 rounded px-2 py-1 min-h-11 md:min-h-0 text-shell-danger underline underline-offset-2" aria-label="Try again">Try again</button>
          <button onClick={() => p.setError(null)} className="shrink-0 rounded px-2 py-1 min-h-11 md:min-h-0 hover:opacity-80" aria-label="Dismiss error">&times;</button>
        </div>
      )}

      {p.notice && (
        <div className="mx-3 mt-2 flex items-center gap-2 rounded-lg bg-shell-surface px-3 py-2 text-xs text-shell-text" role="status">
          <span className="min-w-0 flex-1 [overflow-wrap:anywhere]">{p.notice}</span>
          <button type="button" onClick={p.onOpenRecycle} className="shrink-0 rounded px-2 py-1 underline underline-offset-2">Open Recycle Bin</button>
          <button type="button" onClick={p.onDismissNotice} className="shrink-0 rounded px-2 py-1 hover:opacity-80" aria-label="Dismiss">&times;</button>
        </div>
      )}

      <div
        className={`flex-1 overflow-auto overscroll-contain p-3 relative max-md:pb-8 ${p.dragging && p.canUpload ? "ring-2 ring-accent ring-inset bg-accent/5" : ""}`}
        onDragEnter={p.onDragEnter}
        onDragLeave={p.onDragLeave}
        onDragOver={p.onDragOver}
        onDrop={p.onDrop}
        onContextMenu={(e) => { if ((e.target as HTMLElement).closest('[data-file-row], [data-file-card]')) return; emptyMenu.bind.onContextMenu(e); }}
        onPointerDown={(e) => { if ((e.target as HTMLElement).closest('[data-file-row], [data-file-card]')) return; emptyMenu.bind.onPointerDown(e); }}
        onPointerMove={(e) => { if ((e.target as HTMLElement).closest('[data-file-row], [data-file-card]')) return; emptyMenu.bind.onPointerMove(e); }}
        onPointerUp={emptyMenu.bind.onPointerUp}
        onPointerCancel={emptyMenu.bind.onPointerCancel}
        onTouchEnd={(e) => { if ((e.target as HTMLElement).closest('[data-file-row], [data-file-card]')) return; emptyMenu.bind.onTouchEnd(e); }}
        onKeyDownCapture={emptyMenu.bind.onKeyDownCapture}
        onClickCapture={(e) => { if ((e.target as HTMLElement).closest('[data-file-row], [data-file-card]')) return; emptyMenu.bind.onClickCapture(e); }}
        data-testid="files-scroll-area"
      >
        {p.dragging && p.canUpload && (
          <div className="absolute inset-0 flex items-center justify-center bg-shell-bg/80 z-10 pointer-events-none">
            <div className="flex flex-col items-center gap-2 text-accent">
              <Upload size={40} />
              <span className="text-sm font-medium">Drop files to upload</span>
            </div>
          </div>
        )}

        {p.uploading && (
          <div className="mb-3 flex items-center gap-2 px-3 py-2 rounded-lg bg-accent/10 text-accent text-xs">
            <RefreshCw size={14} className="animate-spin" />
            <span>Uploading...</span>
          </div>
        )}

        {p.loading && p.sortedFiles.length === 0 && !p.uploading && (
          <div className="flex items-center justify-center h-full text-shell-text-tertiary">
            <RefreshCw size={20} className="animate-spin" />
          </div>
        )}

        {!p.loading && p.sortedFiles.length === 0 && !p.error && (
          <div className="flex flex-col items-center justify-center h-full text-shell-text-tertiary gap-2">
            <Folder size={40} className="opacity-30" />
            <span className="text-sm">This folder is empty</span>
            {p.canUpload && (
              <span className="text-xs">{p.isMobile ? "Tap Upload to add files." : "Drag files here or click Upload."}</span>
            )}
          </div>
        )}

        {p.sortedFiles.length > 0 && p.viewMode === "grid" && (
          <div className="grid grid-cols-[repeat(auto-fill,minmax(140px,1fr))] gap-2">
            {p.sortedFiles.map((f) => (
              <FileGridItem
                key={f.path || f.name}
                f={f}
                location={p.location}
                currentPath={p.currentPath}
                openFile={p.openFile}
                isMobile={p.isMobile}
                canReadAndDelete={p.canReadAndDelete}
                isCut={p.clipboard?.mode === "cut" && p.clipboard.location === p.location && p.clipboard.path === f.path}
                menuItems={p.fileMenuItems}
                askDelete={p.askDelete}
                onCycleDocReview={p.onCycleDocReview}
                reviewState={!f.is_dir && isProjectLocation(p.location) ? p.reviewStates[f.path || f.name] ?? null : null}
              />
            ))}
          </div>
        )}

        {p.sortedFiles.length > 0 && p.viewMode === "list" && (
          p.isMobile ? (
            <div className="divide-y divide-shell-border rounded-xl border border-shell-border overflow-hidden" aria-label="File list">
              {p.sortedFiles.map((f) => (
                <FileRow
                  key={f.path || f.name}
                  f={f}
                  location={p.location}
                  currentPath={p.currentPath}
                  openFile={p.openFile}
                  canReadAndDelete={p.canReadAndDelete}
                  askDelete={p.askDelete}
                  menuItems={p.fileMenuItems}
                  isCut={p.clipboard?.mode === "cut" && p.clipboard.location === p.location && p.clipboard.path === f.path}
                  reviewState={!f.is_dir && isProjectLocation(p.location) ? p.reviewStates[f.path || f.name] ?? null : null}
                  onDocReviewClick={!f.is_dir && isProjectLocation(p.location) ? () => p.onCycleDocReview(f.path || f.name, p.reviewStates[f.path || f.name] ?? null) : undefined}
                  isMobile
                />
              ))}
            </div>
          ) : (
            <div className="overflow-x-auto">
              <table className="w-full text-xs min-w-[520px]" aria-label="File list">
                <thead>
                  <tr className="text-left text-shell-text-tertiary border-b border-shell-border">
                    <th className="px-3 py-2 font-medium">Name</th>
                    <th className="px-3 py-2 font-medium w-24">Size</th>
                    <th className="px-3 py-2 font-medium w-32">Modified</th>
                    {isProjectLocation(p.location) && <th className="px-3 py-2 font-medium w-28">Review</th>}
                    <th className="px-3 py-2 w-16"><span className="sr-only">Actions</span></th>
                  </tr>
                </thead>
                <tbody>
                  {p.sortedFiles.map((f) => (
                    <FileRow
                      key={f.path || f.name}
                      f={f}
                      location={p.location}
                      currentPath={p.currentPath}
                      openFile={p.openFile}
                      canReadAndDelete={p.canReadAndDelete}
                      askDelete={p.askDelete}
                      menuItems={p.fileMenuItems}
                      isCut={p.clipboard?.mode === "cut" && p.clipboard.location === p.location && p.clipboard.path === f.path}
                      reviewState={!f.is_dir && isProjectLocation(p.location) ? p.reviewStates[f.path || f.name] ?? null : null}
                      onDocReviewClick={!f.is_dir && isProjectLocation(p.location) ? () => p.onCycleDocReview(f.path || f.name, p.reviewStates[f.path || f.name] ?? null) : undefined}
                    />
                  ))}
                </tbody>
              </table>
            </div>
          )
        )}
      </div>
      {emptyMenu.node}
    </div>
  );
}
