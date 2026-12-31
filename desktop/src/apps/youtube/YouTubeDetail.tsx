import { ChevronLeft, Download, ExternalLink, PlayCircle, RefreshCw, Trash2 } from "lucide-react";
import { useMemo, useRef, useState } from "react";
import { PillButton, PillTabs, RoundButton } from "@/components/look";
import { ContextMenu } from "@/components/ContextMenu";
import type { KnowledgeItem } from "@/lib/knowledge";
import type { DownloadStatus, TranscriptSegment } from "@/lib/youtube";
import { formatTimestamp } from "@/lib/youtube";
import { channelOf, durationOf, formatDate, formatViews, getMeta, videoIdOf, viewsOf } from "./shared";

const QUALITY_OPTIONS = ["360p", "720p", "1080p", "Best"] as const;

function MetaRow({ label, value }: { label: string; value: string }) {
  return (
    <div className="contents">
      <dt className="text-shell-text-secondary">{label}</dt>
      <dd className="m-0 break-words text-shell-text">{value}</dd>
    </div>
  );
}

function TranscriptLine({ seg, onSeek }: { seg: TranscriptSegment; onSeek: (seconds: number) => void }) {
  return (
    <li>
      <button type="button" className="flex w-full min-h-11 items-start gap-3 rounded-[10px] px-2 py-1.5 text-left hover:bg-shell-surface-hover focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-accent" onClick={() => onSeek(seg.start)} aria-label={`Seek to ${formatTimestamp(seg.start)}: ${seg.text}`}>
        <span className="shrink-0 font-mono text-[12px] text-accent">{formatTimestamp(seg.start)}</span>
        <span className="min-w-0 break-words text-[13px] text-shell-text-secondary">{seg.text}</span>
      </button>
    </li>
  );
}

export function YouTubeDetail({
  item,
  loading,
  transcript,
  transcriptLoading,
  onBack,
  showBack,
  onLoadTranscript,
  onSeek,
  onOpenYouTube,
  onReIngest,
  onDownload,
  onDelete,
  downloadStatus,
  reingesting,
  reingestError,
  downloadError,
}: {
  item: KnowledgeItem;
  loading: boolean;
  transcript: TranscriptSegment[];
  transcriptLoading: boolean;
  onBack: () => void;
  showBack: boolean;
  onLoadTranscript: () => void;
  onSeek: (seconds: number) => void;
  onOpenYouTube: () => void;
  onReIngest: () => void;
  onDownload: (quality: string) => void;
  onDelete: () => void;
  downloadStatus: DownloadStatus;
  reingesting: boolean;
  reingestError: string | null;
  downloadError: string | null;
}) {
  const [tab, setTab] = useState("transcript");
  const [qualityMenu, setQualityMenu] = useState<{ x: number; y: number } | null>(null);
  const qualityBtnRef = useRef<HTMLButtonElement>(null);
  const [transcriptSearch, setTranscriptSearch] = useState("");
  // A new search opens every chapter with a hit again.
  const [closedChapters, setClosedChapters] = useState<ReadonlySet<number>>(new Set());
  const meta = getMeta(item);
  const videoId = videoIdOf(item);
  const channel = channelOf(item);
  const downloadLabel =
    downloadStatus.status === "downloading" ? "Downloading…" :
    downloadStatus.status === "complete" ? `Downloaded${downloadStatus.file_size ? ` (${downloadStatus.file_size})` : ""}` :
    downloadStatus.status === "error" ? "Try download again" :
    item.media_path ? "Download again" : "Download";

  const q = transcriptSearch.trim().toLowerCase();
  const filteredTranscript = useMemo(() => {
    if (!q) return transcript;
    return transcript.filter((s) => s.text.toLowerCase().includes(q));
  }, [transcript, q]);

  const chapters = (meta?.chapters ?? []) as Array<{ title: string; start_time: number; end_time: number }>;
  const chapterGroups = useMemo(() => {
    if (chapters.length === 0) return null;
    const groups = chapters.map((chapter, idx) => ({
      chapter,
      idx,
      segments: filteredTranscript.filter((s) => s.start >= chapter.start_time && s.start < chapter.end_time),
    }));
    const outside = filteredTranscript.filter((s) => !chapters.some((ch) => s.start >= ch.start_time && s.start < ch.end_time));
    return { groups, outside };
  }, [chapters, filteredTranscript]);

  const toggleChapter = (idx: number) => {
    setClosedChapters((prev) => {
      const next = new Set(prev);
      if (!next.delete(idx)) next.add(idx);
      return next;
    });
  };

  return (
    <main className="flex min-h-0 min-w-0 flex-1 flex-col overflow-auto p-4 max-md:p-3" aria-label={`${item.title || "Video"} detail`}>
      <div className="mx-auto flex w-full max-w-[980px] flex-col gap-4">
        <div className="flex items-start gap-3">
          {showBack && <RoundButton icon={ChevronLeft} label="Back to list" onClick={onBack} className="shrink-0" />}
          <div className="min-w-0 flex-1">
            <h2 className="m-0 break-words text-xl font-bold text-shell-text">{loading ? "Loading…" : item.title || "Untitled"}</h2>
            {channel && <p className="m-0 mt-1 text-[13px] text-shell-text-secondary">{channel}</p>}
            <div className="mt-2 flex flex-wrap items-center gap-2 text-[12px] text-shell-text-secondary">
              {meta && <span>{formatViews(viewsOf(item))} views</span>}
              {meta && <span>{formatTimestamp(durationOf(item))}</span>}
              {item.categories.map((cat) => <span key={cat} className="rounded-full bg-accent-soft px-2.5 py-1 text-[11px] text-shell-text">{cat}</span>)}
            </div>
          </div>
        </div>

        <div className="overflow-hidden rounded-[20px] bg-black">
          {item.media_path ? (
            <video src={`/api/knowledge/media/${item.media_path}`} controls className="aspect-video w-full bg-black" aria-label={`Video player for ${item.title || "video"}`} />
          ) : videoId ? (
            <iframe
              src={`https://www.youtube.com/embed/${videoId}?enablejsapi=1`}
              title={item.title || "YouTube video"}
              className="aspect-video w-full border-0"
              allow="accelerometer; autoplay; clipboard-write; encrypted-media; gyroscope; picture-in-picture"
              allowFullScreen
            />
          ) : (
            <div className="flex aspect-video w-full items-center justify-center gap-2 bg-shell-bg-deep text-sm text-shell-text-secondary">
              <PlayCircle size={28} aria-hidden="true" />
              <span>No video available</span>
            </div>
          )}
        </div>

        {item.summary && (
          <section className="rounded-[20px] bg-shell-bg-deep p-4">
            <p className="m-0 mb-2 text-[13px] font-medium text-shell-text/70">Summary</p>
            <p className="m-0 whitespace-pre-wrap break-words text-[13px] leading-relaxed text-shell-text">{item.summary}</p>
          </section>
        )}

        <div className="flex flex-wrap gap-2">
          {item.source_url && <PillButton icon={ExternalLink} onClick={onOpenYouTube}>Open on YouTube</PillButton>}
          <PillButton icon={RefreshCw} onClick={onReIngest} disabled={reingesting}>{reingesting ? "Working…" : "Re-ingest"}</PillButton>
          <div className="relative">
            <PillButton ref={qualityBtnRef} icon={Download} onClick={() => {
              if (downloadStatus.status === "downloading") return;
              const r = qualityBtnRef.current?.getBoundingClientRect();
              setQualityMenu(r ? { x: r.left, y: r.bottom + 6 } : { x: 0, y: 0 });
            }} disabled={downloadStatus.status === "downloading"} aria-expanded={!!qualityMenu} aria-haspopup="menu">
              {downloadLabel}
            </PillButton>
            {qualityMenu && downloadStatus.status !== "downloading" && (
              <ContextMenu x={qualityMenu.x} y={qualityMenu.y} onClose={() => { setQualityMenu(null); qualityBtnRef.current?.focus(); }} items={QUALITY_OPTIONS.map((q) => ({ label: q, action: () => onDownload(q) }))} />
            )}
          </div>
          <PillButton icon={Trash2} danger onClick={onDelete}>Delete</PillButton>
        </div>
        {reingestError && <p className="m-0 text-sm text-shell-danger" role="alert">{reingestError}</p>}
        {downloadError && <p className="m-0 text-sm text-shell-danger" role="alert">{downloadError}</p>}

        <PillTabs id="youtube-detail" label="Video sections" tabs={[{ id: "transcript", label: "Transcript" }, { id: "metadata", label: "Metadata" }]} active={tab} onSelect={(id) => { setTab(id); if (id === "transcript") onLoadTranscript(); }} />

        <div role="tabpanel" id="youtube-detail-tabpanel" aria-labelledby={`youtube-detail-tab-${tab}`} className="rounded-[20px] bg-shell-bg-deep p-4">
          {tab === "transcript" && (
            <div className="flex flex-col gap-2">
              {transcriptLoading ? (
                <p className="m-0 text-sm text-shell-text-secondary" role="status">Loading transcript…</p>
              ) : transcript.length === 0 ? (
                <div className="flex flex-col items-start gap-2">
                  <p className="m-0 text-sm text-shell-text-secondary">No transcript loaded.</p>
                  <PillButton onClick={onLoadTranscript}>Load transcript</PillButton>
                </div>
              ) : (
                <>
                  <label className="flex flex-col gap-1 text-[13px] text-shell-text-secondary">
                    <span>Search transcript</span>
                    <input
                      type="search"
                      value={transcriptSearch}
                      onChange={(e) => { setTranscriptSearch(e.target.value); setClosedChapters(new Set()); }}
                      placeholder="Search in transcript"
                      aria-label="Search transcript"
                      className="min-h-11 rounded-[12px] border-0 bg-shell-surface px-3 text-sm text-shell-text outline-none focus-visible:ring-2 focus-visible:ring-accent"
                    />
                  </label>
                  <div className="max-h-[360px] overflow-auto pr-1">
                    {chapterGroups && filteredTranscript.length > 0 ? (
                      <div className="flex flex-col gap-2">
                        {chapterGroups.groups.map(({ chapter, idx, segments }) => {
                          if (q && segments.length === 0) return null;
                          const open = !closedChapters.has(idx);
                          return (
                          <section key={`${chapter.start_time}-${idx}`} className="rounded-[12px] bg-shell-surface">
                            <button type="button" className="flex min-h-11 w-full items-center gap-2 px-3 py-2 text-left text-sm font-medium text-shell-text focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-accent" aria-expanded={open} onClick={() => toggleChapter(idx)}>
                              <span className="shrink-0 font-mono text-[12px] text-accent">{formatTimestamp(chapter.start_time)}</span>
                              <span className="min-w-0 flex-1 truncate">{chapter.title}</span>
                              <span className="text-[12px] text-shell-text-secondary">{open ? "Hide" : "Show"}</span>
                            </button>
                            {open && (
                              <ul className="m-0 flex list-none flex-col gap-1 border-t border-shell-border p-2">
                                {segments.length === 0 ? (
                                  <li className="px-2 py-1 text-[13px] text-shell-text-secondary">No lines in this chapter.</li>
                                ) : segments.map((seg) => (
                                  <TranscriptLine key={`${seg.start}-${seg.end}`} seg={seg} onSeek={onSeek} />
                                ))}
                              </ul>
                            )}
                          </section>
                          );
                        })}
                        {chapterGroups.outside.length > 0 && (
                          <ul className="m-0 flex list-none flex-col gap-1 p-0">
                            {chapterGroups.outside.map((seg) => (
                              <TranscriptLine key={`${seg.start}-${seg.end}`} seg={seg} onSeek={onSeek} />
                            ))}
                          </ul>
                        )}
                      </div>
                    ) : (
                      <ul className="m-0 flex list-none flex-col gap-1 p-0">
                        {filteredTranscript.length === 0 ? (
                          <li className="px-2 py-1 text-[13px] text-shell-text-secondary">No matching transcript lines.</li>
                        ) : filteredTranscript.map((seg) => (
                          <TranscriptLine key={`${seg.start}-${seg.end}`} seg={seg} onSeek={onSeek} />
                        ))}
                      </ul>
                    )}
                  </div>
                </>
              )}
            </div>
          )}
          {tab === "metadata" && (
            <dl className="m-0 grid grid-cols-[minmax(90px,auto)_1fr] gap-x-4 gap-y-2 text-sm">
              <MetaRow label="Video ID" value={meta?.video_id ?? "—"} />
              <MetaRow label="Channel" value={channel || "—"} />
              <MetaRow label="Views" value={meta?.views != null ? String(meta.views) : "—"} />
              <MetaRow label="Likes" value={meta?.likes != null ? String(meta.likes) : "—"} />
              <MetaRow label="Duration" value={meta?.duration != null ? formatTimestamp(meta.duration) : "—"} />
              <MetaRow label="Upload date" value={meta?.upload_date ?? "—"} />
              <MetaRow label="Source URL" value={item.source_url || "—"} />
              <MetaRow label="Status" value={item.status || "—"} />
              <MetaRow label="Added" value={formatDate(item.created_at)} />
            </dl>
          )}
        </div>
      </div>
    </main>
  );
}
