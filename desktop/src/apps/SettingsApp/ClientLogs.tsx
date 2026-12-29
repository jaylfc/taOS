import { useState } from "react";
import { Copy, RefreshCw } from "lucide-react";
import { PillButton, Segmented } from "@/components/look";
import { copyText } from "@/lib/clipboard";
import { Group, Loading, Nothing, Problem, Row } from "./parts";
import { isObject, useRead } from "./use-read";

interface ClientLog {
  id: string;
  level: string;
  message: string;
  source: string;
  url: string;
  stack: string;
  created_at: string;
}

const LEVELS = ["all", "fatal", "error", "warn", "info", "debug"].map((l) => ({ id: l, label: l }));
const LEVEL_TONE: Record<string, string> = { fatal: "text-shell-danger", error: "text-shell-danger", warn: "text-warning-text", info: "text-accent-strong" };

function formatTime(iso: string): string {
  const d = new Date(iso);
  return Number.isNaN(d.getTime()) ? iso : d.toLocaleString();
}

function List({ level }: { level: string }) {
  const { data, failed, busy, reload } = useRead(`/api/client-logs${level === "all" ? "" : `?level=${level}`}`, (b) =>
    isObject(b) && Array.isArray(b.items) ? (b.items as ClientLog[]) : null);
  return (
    <>
      {failed && <Problem onRetry={reload}>Could not read the log.</Problem>}
      <Group title="Captured on this device" lead="Errors and crashes of apps, newest first."
        action={<PillButton icon={RefreshCw} accessibleName="Refresh logs" disabled={busy} onClick={() => void reload()}>Refresh</PillButton>}>
        {!data && busy && <Loading />}
        {data?.length === 0 && <Nothing>No logs captured yet.</Nothing>}
        {data?.map((log) => (
          <Row
            key={log.id}
            title={log.message}
            menu={() => [
              { label: "Copy message", icon: <Copy size={14} />, action: () => void copyText(log.message) },
              ...(log.stack ? [{ label: "Copy stack", icon: <Copy size={14} />, action: () => void copyText(log.stack) }] : []),
            ]}
            hint={(
              <>
                <span className={`font-semibold uppercase ${LEVEL_TONE[log.level] ?? ""}`}>{log.level}</span>
                {" "}{[formatTime(log.created_at), log.source, log.url].filter(Boolean).join(" · ")}
                {log.stack && (
                  <details className="mt-1">
                    <summary className="cursor-pointer rounded outline-none focus-visible:ring-2 focus-visible:ring-accent">Stack</summary>
                    <pre className="m-0 mt-1 select-text whitespace-pre-wrap font-mono text-xs [overflow-wrap:anywhere]">{log.stack}</pre>
                  </details>
                )}
              </>
            )}
          />
        ))}
      </Group>
    </>
  );
}

/** Errors and crashes the browser caught on this device (window.onerror and
 *  unhandledrejection), from GET /api/client-logs. */
export function ClientLogs() {
  const [level, setLevel] = useState("all");
  return (
    <>
      <Segmented label="Filter by level" options={LEVELS} value={level} onPick={setLevel} className="mb-4 [&_button]:capitalize" />
      {/* a list of its own per level: an answer for the last one goes nowhere */}
      <List key={level} level={level} />
    </>
  );
}
