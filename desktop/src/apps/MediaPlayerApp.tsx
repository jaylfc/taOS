import { useEffect, useRef, useState, type CSSProperties } from "react";
import Plyr from "plyr";
import "plyr/dist/plyr.css";
import { ChevronLeft, Film, FolderOpen, Music2 } from "lucide-react";
import { PillButton, RoundButton, useCompact, useMenu } from "@/components/look";

// Our own copy of the icons (by path: the package does not offer the file for import), never from Plyr's server.
const plyrIconsUrl = new URL("../../node_modules/plyr/dist/plyr.svg", import.meta.url).href;
const PLYR_COLOURS = {
  "--plyr-color-main": "var(--color-accent-strong, var(--color-accent))",
  "--plyr-audio-controls-background": "var(--color-shell-surface)",
  "--plyr-audio-control-color": "var(--color-shell-text)",
  "--plyr-audio-control-color-hover": "var(--color-shell-text)",
  "--plyr-audio-control-background-hover": "var(--color-shell-surface-active)",
  "--plyr-audio-progress-buffered-background": "var(--color-shell-surface-active)",
  "--plyr-font-family": "inherit",
} as CSSProperties;
export const mediaPlayerPlyrOptions = { iconUrl: plyrIconsUrl, blankVideo: "" } as const;

export function MediaPlayerApp({ windowId: _windowId, url }: { windowId: string; url?: string }) {
  const root = useRef<HTMLDivElement>(null);
  const compact = useCompact(root);
  const mountRef = useRef<HTMLDivElement>(null);
  const mediaElRef = useRef<HTMLVideoElement | HTMLAudioElement | null>(null);
  const playerRef = useRef<Plyr | null>(null);
  const inputRef = useRef<HTMLInputElement>(null);
  const [mediaUrl, setMediaUrl] = useState<string | null>(url ?? null);
  const [fileName, setFileName] = useState<string>("");
  const [mediaKind, setMediaKind] = useState<"audio" | "video">("video");
  const [error, setError] = useState<string | null>(null);
  const [page, setPage] = useState<"list" | "player">(url ? "player" : "list");
  const [retryKey, setRetryKey] = useState(0);
  const mediaUrlRef = useRef<string | null>(url ?? null);

  useEffect(() => {
    mediaUrlRef.current = mediaUrl;
  }, [mediaUrl]);

  useEffect(() => {
    if (!url) return;
    const current = mediaUrlRef.current;
    if (current?.startsWith("blob:") && current !== url) URL.revokeObjectURL(current);
    setMediaUrl(url);
    const path = decodeURIComponent(url.split("/").pop() ?? "");
    const name = path.split("/").pop() ?? "";
    setFileName(name);
    setMediaKind(/\.(mp3|wav|ogg|flac|m4a|aac|opus)$/i.test(name) ? "audio" : "video");
    setPage("player");
    setError(null);
  }, [url]);

  function kindFor(file: File): "audio" | "video" | null {
    if (file.type.startsWith("audio/")) return "audio";
    if (file.type.startsWith("video/")) return "video";
    if (/\.(mp3|wav|ogg|flac|m4a|aac|opus)$/i.test(file.name)) return "audio";
    if (/\.(mp4|webm|mkv|mov|avi|m4v)$/i.test(file.name)) return "video";
    return null;
  }

  function loadFile(file: File) {
    const current = mediaUrlRef.current;
    if (current?.startsWith("blob:")) URL.revokeObjectURL(current);
    const kind = kindFor(file);
    if (!kind) {
      setMediaUrl(null);
      setFileName(file.name);
      setMediaKind("video");
      setError("This file is not a sound or video the player can open. Open another file to try again.");
      setPage("player");
      return;
    }
    const next = URL.createObjectURL(file);
    setMediaUrl(next);
    setFileName(file.name);
    setMediaKind(kind);
    setError(null);
    setPage("player");
  }

  function handleFileSelect(e: React.ChangeEvent<HTMLInputElement>) {
    const file = e.target.files?.[0];
    if (!file) return;
    loadFile(file);
    e.target.value = "";
  }

  function openPicker() {
    inputRef.current?.click();
  }

  function clearMedia() {
    const current = mediaUrlRef.current;
    if (current?.startsWith("blob:")) URL.revokeObjectURL(current);
    setMediaUrl(null);
    setFileName("");
    setMediaKind("video");
    setError(null);
    setPage("list");
  }

  function retry() {
    if (!mediaUrl) { openPicker(); return; }
    setError(null);
    setRetryKey((n) => n + 1);
  }

  useEffect(() => {
    if (!mountRef.current || !mediaUrl || error) return;
    const mount = mountRef.current;
    mount.innerHTML = "";
    const el = document.createElement(mediaKind === "audio" ? "audio" : "video");
    el.setAttribute("src", mediaUrl);
    el.setAttribute("aria-label", "Media player");
    el.className = mediaKind === "audio" ? "w-full" : "max-h-full w-full";
    el.preload = "metadata";
    el.addEventListener("error", () => setError("Could not play this file. Open another file to try again."));
    mount.appendChild(el);
    mediaElRef.current = el;

    const player = new Plyr(el, {
      controls: ["play-large", "play", "progress", "current-time", "mute", "volume", "fullscreen"],
      ...mediaPlayerPlyrOptions,
      hideControls: false,
    });
    playerRef.current = player;
    void player.play()?.catch?.(() => {});

    return () => {
      player.destroy();
      playerRef.current = null;
      mediaElRef.current = null;
      mount.innerHTML = "";
    };
  }, [mediaUrl, mediaKind, error, retryKey]);

  useEffect(() => {
    return () => {
      const current = mediaUrlRef.current;
      if (current?.startsWith("blob:")) URL.revokeObjectURL(current);
    };
  }, []);

  const menu = useMenu(() => {
    if (!mediaUrl) return [{ label: "Open file", action: openPicker }];
    return [
      { label: "Open file", action: openPicker },
      { label: "Play or pause", action: () => { const p = playerRef.current as unknown as { togglePlay?: (play?: boolean) => void } | null; p?.togglePlay?.(); } },
      { label: "Start over", action: () => { const p = playerRef.current as unknown as { restart?: () => void } | null; p?.restart?.(); } },
      { label: "Close media", action: clearMedia },
    ];
  });

  function onPlayerKeyDown(e: React.KeyboardEvent<HTMLDivElement>) {
    if (e.target instanceof HTMLInputElement || e.target instanceof HTMLTextAreaElement) return;
    if (e.key === "Escape") { e.preventDefault(); if (compact && page === "player") setPage("list"); }
  }

  const fileInput = <input ref={inputRef} type="file" accept="video/*,audio/*" onChange={handleFileSelect} className="hidden" aria-label="Choose media file" />;

  const empty = (
    <div className="flex flex-1 flex-col">
      <div className="flex min-h-[52px] items-center gap-2 border-b border-shell-border bg-shell-bg-deep px-4">
        <h1 className="m-0 min-w-0 flex-1 truncate text-base font-semibold tracking-[-0.01em] text-shell-text">Media Player</h1>
      </div>
      <div className="flex flex-1 flex-col items-center justify-center gap-5 p-8">
        <div className="flex flex-col items-center gap-4 rounded-[20px] bg-shell-surface px-10 py-9 text-center">
          <span className="flex h-14 w-14 items-center justify-center rounded-2xl bg-shell-surface-active text-shell-text/70">
            <Film size={26} aria-hidden="true" />
          </span>
          <div className="flex flex-col gap-1">
            <h2 className="m-0 text-[15px] font-semibold tracking-[-0.01em] text-shell-text">No media loaded</h2>
            <p className="m-0 text-[13px] text-shell-text/70">Pick a video or audio file to start playing.</p>
          </div>
          <PillButton variant="primary" icon={FolderOpen} onClick={openPicker} accessibleName="Open file">
            Open File
          </PillButton>
        </div>
      </div>
    </div>
  );

  const list = mediaUrl ? (
    <div className="flex flex-1 flex-col">
      <div className="flex min-h-[52px] items-center gap-2 border-b border-shell-border bg-shell-bg-deep px-4">
        <h1 className="m-0 min-w-0 flex-1 truncate text-base font-semibold tracking-[-0.01em] text-shell-text">Media Player</h1>
        <RoundButton icon={FolderOpen} label="Open file" onClick={openPicker} />
      </div>
      <div className="flex min-h-0 flex-1 flex-col gap-0.5 overflow-y-auto p-3">
        <button type="button" aria-label={fileName || "Current media"} aria-current="page" onClick={() => setPage("player")} className="flex h-11 w-full shrink-0 items-center gap-[11px] rounded-xl bg-accent-soft px-2.5 text-left text-sm font-semibold text-shell-text">
          {mediaKind === "audio" ? <Music2 aria-hidden="true" size={19} strokeWidth={1.8} className="shrink-0 text-accent-strong" /> : <Film aria-hidden="true" size={19} strokeWidth={1.8} className="shrink-0 text-accent-strong" />}
          <span className="min-w-0 flex-1 truncate">{fileName || "Current media"}</span>
        </button>
      </div>
    </div>
  ) : empty;

  const player = (mediaUrl || error) ? (
    <div className="flex h-full min-h-0 min-w-0 flex-1 flex-col">
      <div className="flex min-h-[52px] flex-none items-center gap-2 border-b border-shell-border bg-shell-bg-deep px-3 py-2">
        {compact && <RoundButton icon={ChevronLeft} label="Back to list" onClick={() => setPage("list")} className="shrink-0" />}
        {!compact && <h1 className="min-w-0 shrink-0 truncate text-sm font-semibold text-shell-text" title="Media Player">Media Player</h1>}
        <span className="min-w-[100px] flex-1 truncate text-[13px] text-shell-text/70" title={fileName}>{fileName}</span>
        <RoundButton icon={FolderOpen} label="Open file" onClick={openPicker} />
      </div>
      {error ? (
        <div className="flex flex-1 flex-col items-center justify-center gap-3 p-6 text-center">
          <div role="alert" className="text-sm text-shell-text">{error}</div>
          <div className="flex items-center gap-2">
            <PillButton variant="primary" icon={FolderOpen} onClick={openPicker} accessibleName="Open another file">Open another file</PillButton>
            {mediaUrl && <PillButton variant="tint" onClick={retry}>Try again</PillButton>}
          </div>
        </div>
      ) : mediaUrl ? (
        <div data-testid="media-canvas" {...menu.bind} tabIndex={0} aria-label="Media view" onKeyDown={onPlayerKeyDown} className="flex min-h-0 flex-1 items-center justify-center overflow-hidden bg-shell-bg-deep p-2 outline-none focus-visible:ring-2 focus-visible:ring-inset focus-visible:ring-accent sm:p-3" style={{ paddingBottom: "max(env(safe-area-inset-bottom, 0px), 0.5rem)" }}>
          <style>{`.media-player-app .plyr__controls button{min-width:44px;min-height:44px;}.media-player-app .plyr--audio .plyr__controls{display:flex;}.media-player-app .plyr{width:100%;}.media-player-app .plyr--audio .plyr__controls{border-radius:20px;}`}</style>
          <div className="media-player-app flex w-full max-w-[720px] flex-col items-center gap-4" style={PLYR_COLOURS}>
            {mediaKind === "audio" && (
              <div data-testid="audio-card" className="flex w-full items-center gap-4 rounded-[20px] bg-shell-surface px-5 py-5 text-shell-text">
                <span className="flex h-14 w-14 shrink-0 items-center justify-center rounded-2xl bg-shell-surface-active text-shell-text/70">
                  <Music2 size={26} aria-hidden="true" />
                </span>
                <div className="min-w-0">
                  <div className="truncate text-[15px] font-semibold tracking-[-0.01em] text-shell-text">{fileName || "Audio file"}</div>
                  <div className="text-[13px] text-shell-text/70">Audio file</div>
                </div>
              </div>
            )}
            <div ref={mountRef} className="w-full" />
          </div>
        </div>
      ) : null}
    </div>
  ) : empty;

  const paneOpen = page === "player" && (!!mediaUrl || !!error);
  return (
    <div ref={root} className="flex h-full min-h-0 overflow-hidden bg-shell-bg text-shell-text">
      {compact && !paneOpen && list}
      {/* Kept while the list is shown: the sound goes on, and coming back finds the same player. */}
      {(!compact || paneOpen || mediaUrl) && (
        <div className="flex min-w-0 flex-1" style={{ display: compact && !paneOpen ? "none" : undefined }}>{player}</div>
      )}
      {fileInput}
      {menu.node}
    </div>
  );
}
