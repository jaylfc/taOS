import { useCallback, useEffect, useRef, useState } from "react";
import { Radio, RefreshCw } from "lucide-react";
import { PillButton } from "@/components/look";
import { createSseConnection } from "@/lib/sse";
import { Group, Loading, Nothing, Problem } from "./parts";
import { isObject, useRead } from "./use-read";

export interface SystemLogSource {
  id: string;
  label: string;
  kind: string;
  available: boolean;
}

const MAX_LIVE_LINES = 500;

/** One journald or file source of the system-logs API (controller, rkllama,
 *  qmd, LLM proxy): where a failed operation of the controller lands. */
export function SystemLogs({ source }: { source: SystemLogSource }) {
  const { data, failed, busy, reload } = useRead(`/api/system-logs/${source.id}?lines=200`, (b) =>
    isObject(b) && Array.isArray(b.lines) ? { lines: b.lines as string[], error: typeof b.error === "string" ? b.error : null } : null);
  const [live, setLive] = useState<string[]>([]);
  const [liveError, setLiveError] = useState<string | null>(null);
  const [tailing, setTailing] = useState(false);
  const stop = useRef<(() => void) | null>(null);
  useEffect(() => () => stop.current?.(), []);

  const refresh = async () => {
    setLiveError(null);
    await reload();
    setLive([]);
  };

  const toggleTail = useCallback(() => {
    if (tailing) {
      stop.current?.();
      stop.current = null;
      setTailing(false);
      return;
    }
    stop.current = createSseConnection({
      url: `/api/system-logs/${source.id}/stream`,
      onMessage: (msg) => {
        let payload: { line?: string; error?: string } | null;
        try {
          payload = JSON.parse(msg.data);
        } catch {
          return;
        }
        if (payload?.line) setLive((prev) => [payload.line as string, ...prev].slice(0, MAX_LIVE_LINES));
        else if (payload?.error) setLiveError(payload.error);
      },
    });
    setTailing(true);
  }, [tailing, source.id]);

  const lines = [...live, ...(data?.lines ?? [])];
  const error = liveError ?? data?.error ?? null;

  return (
    <Group
      title={source.label}
      lead="The last 200 lines, newest first."
      action={(
        <>
          <PillButton icon={Radio} aria-pressed={tailing} variant={tailing ? "primary" : "tint"} onClick={toggleTail}
            accessibleName={tailing ? `Stop live tail of ${source.label}` : `Live tail ${source.label}`}>Live</PillButton>
          <PillButton icon={RefreshCw} accessibleName={`Refresh ${source.label} logs`} disabled={busy} onClick={() => void refresh()}>Refresh</PillButton>
        </>
      )}
    >
      {failed && <Problem onRetry={reload}>Could not read this log source.</Problem>}
      {error && <Problem>{error}</Problem>}
      {!data && busy && <Loading />}
      {data && !error && lines.length === 0 && <Nothing>No log lines yet.</Nothing>}
      {lines.length > 0 && (
        <pre tabIndex={0} aria-label={`${source.label} log`} className="m-0 max-h-[28rem] w-full min-w-0 select-text overflow-y-auto whitespace-pre-wrap rounded-lg font-mono text-xs text-shell-text/70 outline-none [overflow-wrap:anywhere] focus-visible:ring-2 focus-visible:ring-accent">
          {lines.join("\n")}
        </pre>
      )}
    </Group>
  );
}
