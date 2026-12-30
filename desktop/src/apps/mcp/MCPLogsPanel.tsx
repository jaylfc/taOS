import { useEffect, useRef, useState } from "react";
import { ArrowDown, Check, Copy } from "lucide-react";
import { PillButton } from "@/components/look";
import { cn } from "@/lib/utils";
import { createSseConnection } from "@/lib/sse";
import { copyText } from "@/lib/clipboard";
import { getLogs, logStream, readLog, words } from "./api";
import type { LogEntry } from "./types";

const KEEP = 1000;

const logKey = (e: LogEntry) => `${e.ts} ${e.idx ?? ""} ${e.line}`;

/** Every line once, in the order of time: the numbers start again when the server restarts. */
function mergeLogs(one: LogEntry[], other: LogEntry[]): LogEntry[] {
  const all = new Map([...one, ...other].map((e) => [logKey(e), e]));
  return [...all.values()].sort((a, b) => a.ts - b.ts).slice(-KEEP);
}

export function MCPLogsPanel({ serverId, running }: { serverId: string; running: boolean }) {
  const [lines, setLines] = useState<LogEntry[]>([]);
  const [live, setLive] = useState(false);
  const [problem, setProblem] = useState<string | null>(null);
  const [copied, setCopied] = useState<"" | "Copied" | "Copy failed">("");
  const [following, setFollowing] = useState(true);
  const box = useRef<HTMLDivElement>(null);
  // every line there is; `lines` stands still while somebody reads further up
  const all = useRef<LogEntry[]>([]);
  const atEnd = useRef(true);

  function add(more: LogEntry[]) {
    all.current = mergeLogs(all.current, more);
    if (atEnd.current) setLines(all.current);
  }

  // the controller has a log only while the server runs
  useEffect(() => {
    if (!running) return;
    let gone = false;
    setLines([]);
    all.current = [];
    const stop = createSseConnection({
      url: logStream(serverId),
      onOpen: () => {
        setLive(true);
        // the stream brings new lines only; the earlier ones, and those missed while it was away, come from here
        getLogs(serverId).then((earlier) => {
          if (gone) return;
          setProblem(null);
          add(earlier);
        }, (e) => { if (!gone) setProblem(words(e)); });
      },
      onError: () => setLive(false),
      onMessage: (e) => {
        try {
          add([readLog(JSON.parse(e.data))]);
        } catch {
          // not a log line
        }
      },
    });
    return () => { gone = true; stop(); setLive(false); };
  }, [serverId, running]);

  useEffect(() => {
    if (following && box.current) box.current.scrollTop = box.current.scrollHeight;
  }, [lines, following]);

  useEffect(() => {
    if (!copied) return;
    const t = setTimeout(() => setCopied(""), 2000);
    return () => clearTimeout(t);
  }, [copied]);

  function follow(on: boolean) {
    atEnd.current = on;
    setFollowing(on);
    if (on) setLines(all.current);
  }

  if (!running && lines.length === 0) {
    return <p className="mx-auto w-full max-w-[720px] text-sm text-shell-text/70">The server is not running. Its log is here while it runs.</p>;
  }
  return (
    <div className="mx-auto flex h-full min-h-[18rem] w-full max-w-[960px] flex-col gap-3">
      <div className="flex min-h-9 flex-wrap items-center gap-2">
        <span className="inline-flex flex-1 items-center gap-2 text-[13px] text-shell-text/70">
          <span aria-hidden="true" className={cn("size-2 rounded-full", live ? "bg-[var(--color-shell-hue-green)]" : "bg-shell-text/40")} />
          {live ? "Live" : running ? "Connecting..." : "Stopped"}
        </span>
        {!following && <PillButton icon={ArrowDown} onClick={() => follow(true)}>Newest</PillButton>}
        <PillButton icon={copied === "Copied" ? Check : Copy} disabled={lines.length === 0}
          onClick={async () => setCopied((await copyText(lines.map((l) => l.line).join("\n"))) ? "Copied" : "Copy failed")}>
          {copied || "Copy all"}
        </PillButton>
      </div>
      {problem && <p role="alert" className="m-0 text-sm text-shell-danger">{problem}</p>}
      <div ref={box} role="log" aria-label="Server logs" tabIndex={0}
        onScroll={(e) => { const b = e.currentTarget; follow(b.scrollHeight - b.scrollTop - b.clientHeight < 40); }}
        className="min-h-0 flex-1 overflow-auto whitespace-pre-wrap rounded-[20px] bg-shell-bg-deep p-3 font-mono text-[12px] leading-relaxed text-shell-text outline-none [overflow-wrap:anywhere] focus-visible:ring-2 focus-visible:ring-accent">
        {lines.length === 0 ? <p className="m-0 text-shell-text/70">Waiting for the first line...</p> : lines.map((l, i) => (
          <div key={i} className={l.level === "error" ? "text-shell-danger" : undefined}>{l.line || " "}</div>
        ))}
      </div>
    </div>
  );
}
