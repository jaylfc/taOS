import { useState, useEffect, useRef, useCallback } from "react";
import { type AgentState } from "./agent-state";
import { QUIET_TEXT } from "./look";

/** Said instead of a log that cannot be read in this state. */
const UNREADABLE: Partial<Record<AgentState, string>> = {
  stopped: "Logs cannot be read while the agent is stopped. Start it to see them.",
  deploying: "Logs appear once the agent has been set up.",
};

/** The last hundred log lines, read again every ten seconds. */
export function AgentLogsPanel({ agentName, state }: { agentName: string; state: AgentState }) {
  const unreadable = UNREADABLE[state];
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
      // The controller answers 200 with this when it cannot get into the container.
      if (logText.startsWith("Error getting logs:")) {
        setLogs("Logs cannot be read because the agent's container is not answering.");
        return;
      }
      setLogs(logText || `${at()} No logs available for ${agentName}.`);
    } catch {
      setLogs(`${at()} Unable to reach log endpoint for ${agentName}.\n${at()} Agent may not be running or the API is unavailable.`);
    }
  }, [agentName]);

  useEffect(() => {
    if (unreadable) return;
    void fetchLogs();
    const interval = setInterval(fetchLogs, 10_000);
    return () => clearInterval(interval);
  }, [fetchLogs, unreadable]);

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
      {unreadable ?? logs}
    </pre>
  );
}
