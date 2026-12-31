import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { ChevronLeft, Eye, HardDrive, PlayCircle } from "lucide-react";
import { Dialog, PillButton, PillTabs, RoundButton, SearchField, SideItem, SideList, useCompact } from "@/components/look";
import { deleteItem, getItem, ingestUrl } from "@/lib/knowledge";
import type { KnowledgeItem } from "@/lib/knowledge";
import { downloadVideo, getDownloadStatus, getTranscript, ingestVideo } from "@/lib/youtube";
import type { DownloadStatus, TranscriptSegment } from "@/lib/youtube";
import { useEscapeBack } from "./reader/shared";
import { listAllVideos } from "./youtube/all-videos";
import { YouTubeDetail } from "./youtube/YouTubeDetail";
import { ListEmpty, VideoRow } from "./youtube/YouTubeList";
import { filterLabel, isMonitored, matchesFilter, type SidebarFilter, type SortMode } from "./youtube/shared";

const sortItems = (items: KnowledgeItem[], sortMode: SortMode) => {
  const list = [...items];
  if (sortMode === "newest") list.sort((a, b) => b.created_at - a.created_at);
  else if (sortMode === "updated") list.sort((a, b) => b.updated_at - a.updated_at);
  else list.sort((a, b) => a.title.localeCompare(b.title));
  return list;
};

function SourceNav({ filter, counts, onPick }: { filter: SidebarFilter; counts: { all: number; downloaded: number; monitored: number }; onPick: (f: SidebarFilter) => void }) {
  const is = (f: SidebarFilter) => JSON.stringify(filter) === JSON.stringify(f);
  return (
    <nav aria-label="Sources" className="flex flex-col gap-0.5">
      <SideItem icon={PlayCircle} label="All videos" count={counts.all || undefined} selected={is("all")} onClick={() => onPick("all")} />
      <SideItem icon={HardDrive} label="Downloaded" count={counts.downloaded || undefined} selected={is("downloaded")} onClick={() => onPick("downloaded")} />
      <SideItem icon={Eye} label="Monitored" count={counts.monitored || undefined} selected={is("monitored")} onClick={() => onPick("monitored")} />
    </nav>
  );
}

const SORTS = [{ id: "newest", label: "Newest" }, { id: "updated", label: "Updated" }, { id: "alpha", label: "A–Z" }];

function SortPicker({ value, onChange }: { value: SortMode; onChange: (v: SortMode) => void }) {
  return (
    <div className="mt-2 flex flex-col gap-1 px-1">
      <p className="m-0 px-1.5 pb-1 text-[13px] font-medium text-shell-text/70">Sort</p>
      <PillTabs label="Sort order" tabs={SORTS} active={value} onSelect={(id) => onChange(id as SortMode)} />
    </div>
  );
}

function FilterControls({ filter, counts, sortMode, onPick, onSort, channelEntries, categoryEntries }: {
  filter: SidebarFilter;
  counts: { all: number; downloaded: number; monitored: number };
  sortMode: SortMode;
  onPick: (f: SidebarFilter) => void;
  onSort: (v: SortMode) => void;
  channelEntries: [string, number][];
  categoryEntries: [string, number][];
}) {
  return (
    <>
      <SourceNav filter={filter} counts={counts} onPick={onPick} />
      <SortPicker value={sortMode} onChange={onSort} />
      {channelEntries.length > 0 && (
        <div className="mt-3 flex flex-col gap-0.5">
          <p className="m-0 px-1.5 pb-1 text-[13px] font-medium text-shell-text/70">Channels</p>
          {channelEntries.map(([name, count]) => (
            <SideItem key={name} icon={PlayCircle} label={name} count={count} selected={typeof filter === "object" && "channel" in filter && filter.channel === name} onClick={() => onPick({ channel: name })} />
          ))}
        </div>
      )}
      {categoryEntries.length > 0 && (
        <div className="mt-3 flex flex-col gap-0.5">
          <p className="m-0 px-1.5 pb-1 text-[13px] font-medium text-shell-text/70">Categories</p>
          {categoryEntries.map(([name, count]) => (
            <SideItem key={name} icon={PlayCircle} label={name} count={count} selected={typeof filter === "object" && "category" in filter && filter.category === name} onClick={() => onPick({ category: name })} />
          ))}
        </div>
      )}
      <div className="mt-3 flex flex-col gap-0.5">
        <p className="m-0 px-1.5 pb-1 text-[13px] font-medium text-shell-text/70">Status</p>
        {(["ready", "processing", "error"] as const).map((s) => (
          <SideItem key={s} icon={PlayCircle} label={s.charAt(0).toUpperCase() + s.slice(1)} selected={typeof filter === "object" && "status" in filter && filter.status === s} onClick={() => onPick({ status: s })} />
        ))}
      </div>
    </>
  );
}

export function YouTubeApp({ windowId: _windowId }: { windowId: string }) {
  const root = useRef<HTMLDivElement>(null);
  const compact = useCompact(root);
  const [items, setItems] = useState<KnowledgeItem[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [search, setSearch] = useState("");
  const [sortMode, setSortMode] = useState<SortMode>("newest");
  const [filter, setFilter] = useState<SidebarFilter>("all");
  const [filterOpen, setFilterOpen] = useState(false);
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const [detailItem, setDetailItem] = useState<KnowledgeItem | null>(null);
  const [detailLoading, setDetailLoading] = useState(false);
  const [transcript, setTranscript] = useState<TranscriptSegment[]>([]);
  const [transcriptLoading, setTranscriptLoading] = useState(false);
  const [downloadStatus, setDownloadStatus] = useState<DownloadStatus>({ status: "idle" });
  const [reingesting, setReingesting] = useState(false);
  const [reingestError, setReingestError] = useState<string | null>(null);
  const [pendingDelete, setPendingDelete] = useState<KnowledgeItem | null>(null);
  const [deleting, setDeleting] = useState(false);
  const [deleteError, setDeleteError] = useState<string | null>(null);
  const [downloadError, setDownloadError] = useState<string | null>(null);
  const listReq = useRef(0);
  const detailReq = useRef(0);
  const downloadPoll = useRef<ReturnType<typeof setInterval> | null>(null);

  const loadItems = useCallback(async () => {
    const req = ++listReq.current;
    setLoading(true);
    setError(null);
    try {
      const all = await listAllVideos(() => req === listReq.current);
      if (req === listReq.current) setItems(all);
    } catch (err) {
      if (req !== listReq.current) return;
      setItems([]);
      const msg = err instanceof Error ? err.message : "";
      setError(msg && msg.includes("Could not load videos") ? msg : "Could not load videos. Check your connection and try again.");
    } finally {
      if (req === listReq.current) setLoading(false);
    }
  }, []);

  useEffect(() => { void loadItems(); }, [loadItems]);

  useEffect(() => () => { if (downloadPoll.current) clearInterval(downloadPoll.current); }, []);

  const transcriptReq = useRef(0);
  const loadTranscript = useCallback(async (itemId?: string) => {
    const id = itemId ?? detailItem?.id;
    if (!id) return;
    const req = ++transcriptReq.current;
    setTranscriptLoading(true);
    try {
      const segs = await getTranscript(id);
      if (req !== transcriptReq.current) return;
      if (Array.isArray(segs) && segs.length > 0) setTranscript(segs);
    } catch {
      /* keep existing transcript */
    } finally {
      if (req === transcriptReq.current) setTranscriptLoading(false);
    }
  }, [detailItem?.id]);

  const startDownloadPoll = useCallback((itemId: string) => {
    if (downloadPoll.current) { clearInterval(downloadPoll.current); downloadPoll.current = null; }
    // The server forgets a download when it restarts and then says "idle"; one such answer can also be a lost request.
    let idle = 0;
    // An answer can come after another video was opened: this timer only ever stops itself.
    const timer = setInterval(async () => {
      let ds = await getDownloadStatus(itemId);
      if (downloadPoll.current !== timer) return;
      idle = ds.status === "idle" ? idle + 1 : 0;
      if (idle > 0 && idle < 3) return;
      if (idle >= 3) ds = { status: "error" };
      setDownloadStatus((prev) => (prev.status === ds.status && prev.file_size === ds.file_size ? prev : ds));
      if (ds.status === "complete" || ds.status === "error") {
        clearInterval(timer);
        downloadPoll.current = null;
        if (ds.status === "complete") {
          const full = await getItem(itemId);
          if (full) {
            // the list hears of it also when the person has gone on
            setItems((prev) => prev.map((i) => (i.id === full.id ? full : i)));
            setDetailItem((cur) => (cur?.id === itemId ? full : cur));
          }
        } else {
          setDownloadError("The download did not finish. Try again.");
        }
      }
    }, 2000);
    downloadPoll.current = timer;
  }, []);

  const openDetail = useCallback(async (item: KnowledgeItem) => {
    const req = ++detailReq.current;
    if (downloadPoll.current) { clearInterval(downloadPoll.current); downloadPoll.current = null; }
    setSelectedId(item.id);
    setDetailItem(item);
    setDetailLoading(true);
    setDeleteError(null);
    setDownloadError(null);
    setReingestError(null);
    setReingesting(false);
    transcriptReq.current += 1;
    setTranscriptLoading(false);
    const metaSegs = (item.metadata as { transcript_segments?: TranscriptSegment[] } | null)?.transcript_segments;
    setTranscript(Array.isArray(metaSegs) ? metaSegs : []);
    setDownloadStatus({ status: "idle" });
    void (async () => {
      const segs = await getTranscript(item.id).catch(() => []);
      if (req !== detailReq.current) return;
      if (Array.isArray(segs) && segs.length > 0) setTranscript(segs);
    })();
    try {
      const [full, ds] = await Promise.all([getItem(item.id), getDownloadStatus(item.id)]);
      if (req !== detailReq.current) return;
      if (full) {
        setDetailItem(full);
        setItems((prev) => prev.map((i) => (i.id === full.id ? full : i)));
        const fullSegs = (full.metadata as { transcript_segments?: TranscriptSegment[] } | null)?.transcript_segments;
        if (Array.isArray(fullSegs) && fullSegs.length > 0) setTranscript(fullSegs);
      }
      setDownloadStatus(ds);
      if (ds.status === "downloading") startDownloadPoll(item.id);
      if (ds.status === "error") setDownloadError("The download did not finish. Try again.");
    } catch {
      /* keep the list item on screen */
    } finally {
      if (req === detailReq.current) setDetailLoading(false);
    }
  }, [startDownloadPoll]);

  const goBack = useCallback(() => {
    detailReq.current += 1;
    if (downloadPoll.current) { clearInterval(downloadPoll.current); downloadPoll.current = null; }
    setSelectedId(null);
    setDetailItem(null);
    transcriptReq.current += 1;
    setTranscript([]);
    setTranscriptLoading(false);
    setDownloadStatus({ status: "idle" });
    setDownloadError(null);
    setReingestError(null);
    setReingesting(false);
  }, []);

  useEscapeBack(selectedId !== null, goBack, root);

  const handleSeek = useCallback((seconds: number) => {
    const video = root.current?.querySelector("video");
    if (video instanceof HTMLVideoElement) {
      video.currentTime = seconds;
      void video.play().catch(() => undefined);
      return;
    }
    const iframe = root.current?.querySelector("iframe");
    const win = iframe instanceof HTMLIFrameElement ? iframe.contentWindow : null;
    win?.postMessage(JSON.stringify({ event: "command", func: "seekTo", args: [seconds, true] }), "*");
  }, []);

  const handleOpenYouTube = useCallback((url: string) => { window.open(url, "_blank", "noopener,noreferrer"); }, []);

  const handleReIngest = useCallback(async () => {
    if (!detailItem?.source_url) return;
    const visit = detailReq.current;   // opening another video or going back ends this visit
    setReingesting(true);
    setReingestError(null);
    try {
      const r = await ingestVideo(detailItem.source_url);
      const r2 = await ingestUrl(detailItem.source_url, { title: detailItem.title, categories: detailItem.categories, source: "library" });
      if (!r && !r2) {
        if (visit === detailReq.current) setReingestError("Could not start re-ingest. Try again.");
        return;
      }
      const full = await getItem(detailItem.id);
      if (full) {
        if (visit === detailReq.current) setDetailItem(full);
        setItems((prev) => prev.map((i) => (i.id === full.id ? full : i)));
      }
    } catch {
      if (visit === detailReq.current) setReingestError("Could not start re-ingest. Try again.");
    } finally {
      if (visit === detailReq.current) setReingesting(false);
    }
  }, [detailItem]);

  const handleDownload = useCallback(async (quality: string) => {
    if (!detailItem) return;
    if (downloadPoll.current) { clearInterval(downloadPoll.current); downloadPoll.current = null; }
    setDownloadError(null);
    setDownloadStatus({ status: "downloading" });
    const visit = detailReq.current;
    const started = await downloadVideo(detailItem.id, quality);
    if (visit !== detailReq.current) return;   // that video asks for its state when it is opened again
    if (!started) {
      setDownloadStatus({ status: "error" });
      setDownloadError("The download could not start. Try again.");
      return;
    }
    startDownloadPoll(detailItem.id);
  }, [detailItem, startDownloadPoll]);

  const requestDelete = useCallback((item: KnowledgeItem) => {
    setDeleteError(null);
    setPendingDelete(item);
  }, []);

  const confirmDelete = useCallback(async () => {
    if (!pendingDelete) return;
    const item = pendingDelete;
    setDeleting(true);
    const ok = await deleteItem(item.id).finally(() => setDeleting(false));
    if (!ok) {
      setDeleteError("Could not delete this video. Try again.");
      return;
    }
    setPendingDelete(null);
    setDeleteError(null);
    setItems((prev) => prev.filter((i) => i.id !== item.id));
    if (selectedId === item.id) goBack();
  }, [pendingDelete, selectedId, goBack]);

  const filtered = useMemo(() => {
    const q = search.trim().toLowerCase();
    const list = items.filter((item) => {
      if (!matchesFilter(item, filter)) return false;
      if (!q) return true;
      const meta = item.metadata as { channel?: string; transcript_segments?: Array<{ text?: string }> } | null;
      const transcriptText = Array.isArray(meta?.transcript_segments) ? meta!.transcript_segments!.map((s) => s?.text ?? "").join(" ") : "";
      const hay = [item.title, item.author, meta?.channel ?? "", ...(item.categories || []), transcriptText].join(" ").toLowerCase();
      return hay.includes(q);
    });
    return sortItems(list, sortMode);
  }, [items, filter, search, sortMode]);

  const counts = useMemo(() => ({ all: items.length, downloaded: items.filter((i) => i.media_path != null).length, monitored: items.filter(isMonitored).length }), [items]);
  const channelEntries = useMemo(() => {
    const map = new Map<string, number>();
    for (const item of items) {
      const ch = ((item.metadata as { channel?: string } | null)?.channel) || item.author || "";
      if (ch) map.set(ch, (map.get(ch) ?? 0) + 1);
    }
    return [...map.entries()].sort((a, b) => a[0].localeCompare(b[0]));
  }, [items]);
  const categoryEntries = useMemo(() => {
    const map = new Map<string, number>();
    for (const item of items) for (const cat of item.categories || []) map.set(cat, (map.get(cat) ?? 0) + 1);
    return [...map.entries()].sort((a, b) => a[0].localeCompare(b[0]));
  }, [items]);

  const listBody = (
    <div className={compact ? "" : "min-h-0 flex-1 overflow-auto px-4 py-3"}>
      {loading ? (
        <div className="flex flex-col gap-3" role="status" aria-live="polite" aria-label="Loading">
          <div className="h-24 rounded-[20px] bg-shell-surface-active" />
          <div className="h-24 rounded-[20px] bg-shell-surface-active" />
          <span className="sr-only">Loading…</span>
        </div>
      ) : error ? (
        <div className="flex flex-col items-start gap-3 rounded-[20px] bg-shell-bg-deep p-4 text-sm text-shell-text" role="alert">
          <p className="m-0">{error}</p>
          <PillButton onClick={() => void loadItems()}>Try again</PillButton>
        </div>
      ) : filtered.length === 0 ? (
        <ListEmpty search={search} />
      ) : (
        <ul className="m-0 grid list-none gap-3 p-0 [grid-template-columns:repeat(auto-fill,minmax(min(100%,340px),1fr))]" aria-label="YouTube videos">
          {filtered.map((item) => (
            <VideoRow key={item.id} item={item} selected={selectedId === item.id} onOpen={() => void openDetail(item)}
              onOpenYouTube={() => handleOpenYouTube(item.source_url)} onDelete={() => requestDelete(item)} />
          ))}
        </ul>
      )}
    </div>
  );

  // on the desktop the open video stands where the list was: choosing a source shows the list again
  const pickFilter = (f: SidebarFilter) => { setFilter(f); if (selectedId) goBack(); };
  const filterControls = (
    <FilterControls filter={filter} counts={counts} sortMode={sortMode} onPick={pickFilter} onSort={setSortMode} channelEntries={channelEntries} categoryEntries={categoryEntries} />
  );

  const sidePane = (
    <SideList title="YouTube" query={search} onQueryChange={(q) => { setSearch(q); if (q && selectedId) goBack(); }} searchLabel="Search videos" searchPlaceholder="Search videos">
      {filterControls}
    </SideList>
  );

  const mainList = (
    <main className="flex min-h-0 min-w-0 flex-1 flex-col overflow-hidden" aria-label="YouTube video list">
      <div className="flex items-center gap-3 px-4 pt-4 max-md:px-3">
        <h2 className="m-0 min-w-0 flex-1 truncate text-lg font-bold text-shell-text">{filterLabel(filter)}</h2>
        <span className="shrink-0 text-[13px] text-shell-text-secondary">{filtered.length}</span>
      </div>
      {listBody}
    </main>
  );

  const detailTranscript = transcript.length > 0 ? transcript : ((detailItem?.metadata as { transcript_segments?: TranscriptSegment[] } | null)?.transcript_segments ?? []);
  const detailPane = detailItem ? (
    <YouTubeDetail key={detailItem.id} item={detailItem} loading={detailLoading} transcript={detailTranscript} transcriptLoading={transcriptLoading}
      onBack={goBack} showBack={!compact} onLoadTranscript={() => void loadTranscript(detailItem.id)} onSeek={handleSeek}
      onOpenYouTube={() => handleOpenYouTube(detailItem.source_url)} onReIngest={() => void handleReIngest()}
      onDownload={(q) => void handleDownload(q)} onDelete={() => requestDelete(detailItem)} downloadStatus={downloadStatus}
      reingesting={reingesting} reingestError={reingestError} downloadError={downloadError} />
  ) : null;

  const activeFilterName = filter === "all" ? "" : `: ${filterLabel(filter)}`;
  const mobileList = (
    <div className="flex h-full min-h-0 flex-col overflow-hidden bg-shell-bg">
      <div className="flex items-center gap-2 px-4 py-3"><PlayCircle size={16} className="text-accent" aria-hidden="true" /><h1 className="m-0 text-sm font-semibold text-shell-text">YouTube</h1></div>
      <div className="min-h-0 flex-1 overflow-auto px-3 pb-3">
        <div className="mb-3 flex items-center gap-2">
          <div className="min-w-0 flex-1"><SearchField value={search} onChange={setSearch} label="Search videos" placeholder="Search videos" /></div>
          <PillButton onClick={() => setFilterOpen(true)} aria-haspopup="dialog">{`Filter${activeFilterName}`}</PillButton>
        </div>
        <div className="flex items-center gap-2 px-1 pb-2">
          <p className="m-0 min-w-0 flex-1 truncate text-[13px] font-medium text-shell-text/70">{filterLabel(filter)}</p>
          <span className="shrink-0 text-[13px] text-shell-text-secondary">{filtered.length}</span>
        </div>
        {listBody}
      </div>
      {filterOpen && (
        <Dialog title="Filter and sort" onClose={() => setFilterOpen(false)} actions={<PillButton onClick={() => setFilterOpen(false)}>Done</PillButton>}>
          <div className="flex flex-col gap-1">{filterControls}</div>
        </Dialog>
      )}
    </div>
  );

  return (
    <div ref={root} tabIndex={-1} className="flex h-full min-h-0 flex-col overflow-hidden bg-shell-bg text-shell-text">
      {compact ? (
        detailItem ? (
          <div className="flex h-full min-h-0 flex-col overflow-hidden">
            <div className="flex shrink-0 items-center gap-2 px-3 py-2">
              <RoundButton icon={ChevronLeft} label="Back to YouTube" onClick={goBack} />
              <p className="m-0 min-w-0 flex-1 truncate text-sm font-semibold text-shell-text">{detailItem.title || "YouTube"}</p>
            </div>
            <div className="flex min-h-0 flex-1 flex-col overflow-hidden">{detailPane}</div>
          </div>
        ) : mobileList
      ) : (
        <div className="flex min-h-0 flex-1 overflow-hidden">
          {sidePane}
          <div className="flex min-h-0 min-w-0 flex-1 flex-col overflow-hidden border-l border-shell-border">{detailPane ?? mainList}</div>
        </div>
      )}
      {pendingDelete && (
        <Dialog title="Delete this video?" busy={deleting} onClose={() => { setPendingDelete(null); setDeleteError(null); }} actions={
          <>
            <PillButton disabled={deleting} onClick={() => { setPendingDelete(null); setDeleteError(null); }}>Cancel</PillButton>
            <PillButton danger disabled={deleting} onClick={() => void confirmDelete()}>{deleting ? "Deleting" : "Delete video"}</PillButton>
          </>
        }>
          <p className="m-0">This removes it from your library. This cannot be undone.</p>
          {deleteError && <p className="m-0 text-sm text-shell-danger" role="alert">{deleteError}</p>}
        </Dialog>
      )}
    </div>
  );
}
