import { useEffect, useRef } from "react";
import { Button } from "@/components/ui";
import type { DownloadState } from "./types";

export function DownloadProgressRow({
  name,
  state,
  onUpdate,
  onComplete,
  onRetry,
  canRetry,
}: {
  name: string;
  state: DownloadState;
  onUpdate: (next: DownloadState) => void;
  onComplete: () => void;
  onRetry: () => void;
  canRetry: boolean;
}) {
  const timer = useRef<ReturnType<typeof setTimeout>>(undefined);
  const { downloadId, status } = state;

  useEffect(() => {
    if (!downloadId || status === "complete" || status === "error") return undefined;
    let failures = 0;
    let cancelled = false;
    const controller = new AbortController();

    const schedule = () => {
      timer.current = setTimeout(() => void poll(), 1000);
    };

    const poll = async () => {
      if (cancelled) return;
      try {
        const res = await fetch(`/api/models/downloads/${downloadId}`, {
          credentials: "include",
          signal: controller.signal,
        });
        const data = await res.json().catch(() => null);
        if (!res.ok || !data || typeof data !== "object") throw new Error("invalid poll");
        failures = 0;
        if (cancelled) return;
        if (data.status === "complete") {
          onUpdate({ ...state, downloadId, percent: 100, status: "complete" });
          onComplete();
        } else if (data.status === "error") {
          onUpdate({
            ...state,
            downloadId,
            percent: data.percent ?? state.percent,
            status: "error",
            error: data.error || "Download failed",
          });
        } else {
          onUpdate({
            ...state,
            downloadId,
            percent: data.percent ?? state.percent,
            status: "downloading",
          });
          schedule();
        }
      } catch (e) {
        if (cancelled || (e as { name?: string })?.name === "AbortError") return;
        if (++failures >= 3) {
          onUpdate({
            ...state,
            downloadId,
            status: "error",
            error: "Lost contact with the download; retry to continue",
          });
          return;
        }
        schedule();
      }
    };

    void poll();
    return () => {
      cancelled = true;
      controller.abort();
      if (timer.current) clearTimeout(timer.current);
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [downloadId, status]);

  const progress = Math.min(100, Math.round(state.percent));
  if (state.status === "error") {
    return (
      <div className="flex items-center justify-between gap-2">
        <span className="text-xs text-red-400 truncate" role="alert">
          {name}: {state.error || "Download failed"}
        </span>
        {canRetry && (
          <Button variant="outline" size="sm" onClick={onRetry}>
            Retry
          </Button>
        )}
      </div>
    );
  }
  return (
    <div className="space-y-1.5">
      <div className="flex items-center justify-between text-xs">
        <span className="text-shell-text-secondary truncate">{name}</span>
        <span className="tabular-nums text-shell-text-tertiary">{progress}%</span>
      </div>
      <div
        className="h-1.5 w-full rounded-full bg-white/5"
        role="progressbar"
        aria-valuenow={progress}
        aria-valuemin={0}
        aria-valuemax={100}
      >
        <div className="h-full rounded-full bg-accent transition-all duration-300" style={{ width: `${progress}%` }} />
      </div>
    </div>
  );
}
