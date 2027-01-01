import { AlertTriangle, Loader2 } from "lucide-react";
import type { AudioState, AudioStates } from "./audio-tracks";
import type { Track } from "./types";

/* What the Studio shows for an imported audio track: its clip in the lane and
 * the line under the transport while a file is loading or has failed. */

export function formatLength(seconds: number): string {
  const s = Math.round(seconds);
  return `${Math.floor(s / 60)}:${String(s % 60).padStart(2, "0")}`;
}

export function AudioClip({
  track,
  state,
  width,
  color,
  selected,
}: {
  track: Track;
  state: AudioState | undefined;
  width: number;
  color: string;
  selected: boolean;
}) {
  const failed = state?.status === "failed";
  const ready = state?.status === "ready" ? state : null;
  const length = ready?.seconds ?? track.audioSeconds;
  const detail = failed ? "could not be loaded" : !ready ? "loading" : formatLength(ready.seconds);
  return (
    <div
      role="img"
      aria-label={`${track.name}, audio, ${detail}`}
      data-testid={`audio-clip-${track.id}`}
      className={`absolute left-0 top-[9px] h-[44px] overflow-hidden rounded-[8px] border ${
        failed ? "border-dashed border-amber-500 bg-amber-500/15 text-shell-text" : "border-white/[0.18] text-white"
      } ${selected ? "outline outline-2 outline-offset-[-1px] outline-accent" : ""}`}
      style={{ width, background: failed ? undefined : color, opacity: track.muted ? 0.5 : 1 }}
    >
      {ready && (
        <svg
          aria-hidden="true"
          className="absolute inset-x-0 bottom-[3px] h-[24px] w-full"
          viewBox={`0 0 ${ready.peaks.length} 100`}
          preserveAspectRatio="none"
        >
          {ready.peaks.map((peak, i) => {
            const h = Math.max(4, peak * 100);
            return <rect key={i} x={i} y={(100 - h) / 2} width={0.65} height={h} fill="currentColor" opacity={0.8} />;
          })}
        </svg>
      )}
      <span className="absolute inset-x-2 top-[4px] flex items-center gap-1.5 text-[9.5px] font-bold">
        {failed && <AlertTriangle size={11} className="flex-none" />}
        <span className="truncate">
          {failed ? "Couldn't load audio" : track.name}
          {track.muted ? " (muted)" : ""}
        </span>
        {!failed && length !== undefined && <span className="ml-auto flex-none tabular-nums">{formatLength(length)}</span>}
      </span>
      {!ready && !failed && (
        <span className="absolute bottom-[6px] left-2 flex items-center gap-1.5 text-[9.5px]">
          <Loader2 size={11} className="animate-spin motion-reduce:animate-none" />
          Loading audio
        </span>
      )}
    </div>
  );
}

export function AudioNotice({
  tracks,
  audio,
  preparing,
  onRetry,
}: {
  tracks: Track[];
  audio: AudioStates;
  preparing: boolean;
  onRetry: () => void;
}) {
  const failed = tracks.filter((t) => audio[t.id]?.status === "failed");
  const waiting = preparing && tracks.some((t) => audio[t.id]?.status === "loading");
  if (!waiting && failed.length === 0) return null;
  return (
    <div
      role="status"
      className="flex flex-none flex-wrap items-center gap-x-3 gap-y-1 border-b border-shell-border bg-amber-500/10 px-5 py-2 text-[12px] text-shell-text"
    >
      {waiting ? (
        <span className="flex items-center gap-2">
          <Loader2 size={13} className="animate-spin motion-reduce:animate-none" />
          Loading audio. Playback starts when it is ready.
        </span>
      ) : (
        <>
          <AlertTriangle size={13} className="flex-none" />
          <span>Couldn't load the audio for {failed.map((t) => `"${t.name}"`).join(", ")}.</span>
          <button
            type="button"
            onClick={onRetry}
            className="rounded-lg border border-shell-border bg-shell-surface px-2.5 py-1 font-semibold hover:bg-shell-surface-hover"
          >
            Try again
          </button>
        </>
      )}
    </div>
  );
}
