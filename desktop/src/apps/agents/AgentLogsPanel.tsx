import { useState, useEffect, useRef, useCallback } from "react";
import { QUIET_TEXT } from "./look";

/** The last hundred log lines, read again every ten seconds. */
export function AgentLogsPanel({ agentName }: { agentName: string }) {
  const [logs, setLogs] = useState<string>("Fetching logs...");
  const scrollRef = useRef<HTMLPreElement>(null);

  const fetchLogs = useCallback(async () => {
    const at = () => `[${new Date().toLocaleTimeString()}]`;
    try {
      const res = await fetch(
        `/api/agents/${encodeURIComponent(agentName)}/logs?lines=100`,
        { headers: { Accept: "application/json" } },
      );
      if (!res.ok) {
        setLogs(`${at()} Log fetch failed (${res.status}) for ${agentName}.`);
        return;
      }
      const data = await res.json();
      const logText = typeof data?.logs === "string"
        ? data.logs
        : Array.isArray(data?.logs)
          ? data.logs.join("\n")
          : JSON.stringify(data);
      setLogs(logText || `${at()} No logs available for ${agentName}.`);
    } catch {
      setLogs(`${at()} Unable to reach log endpoint for ${agentName}.\n${at()} Agent may not be running or the API is unavailable.`);
    }
  }, [agentName]);

  useEffect(() => {
    void fetchLogs();
    const interval = setInterval(fetchLogs, 10_000);
    return () => clearInterval(interval);
  }, [fetchLogs]);

  useEffect(() => {
    if (scrollRef.current) scrollRef.current.scrollTop = scrollRef.current.scrollHeight;
  }, [logs]);

  return (
    <pre
      ref={scrollRef}
      tabIndex={0}
      aria-label={`Logs of ${agentName}`}
      className={`m-0 h-full overflow-auto whitespace-pre-wrap p-4 font-mono text-xs leading-relaxed outline-none focus-visible:ring-2 focus-visible:ring-inset focus-visible:ring-accent ${QUIET_TEXT}`}
    >
      {logs}
    </pre>
  );
}
