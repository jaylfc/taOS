import { useEffect, useState } from "react";
import { fetchAgentEngine, repairAgentEngine, waitForAgentEngine, watchFailedEngine, type AgentEngine } from "@/lib/taos-agent-engine";

/** Above the chat: how far the agent's one-time setup is, or what went wrong and a Repair button. */
export function TaosAgentEngineNotice({
  engine,
  onChange,
}: {
  engine: AgentEngine | null;
  onChange: (e: AgentEngine) => void;
}) {
  const [problem, setProblem] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const state = engine?.engine.state;
  const triesAgain = state === "failed" && engine?.engine.reason !== "unsupported";

  useEffect(() => {
    if (state !== "downloading") return;
    let on = true;
    void waitForAgentEngine((e) => on && onChange(e));
    return () => {
      on = false;
    };
  }, [state, onChange]);

  useEffect(() => (triesAgain ? watchFailedEngine(onChange) : undefined), [triesAgain, onChange]);

  if (!engine) return null;
  if (state === "downloading") {
    return (
      <p className="text-xs text-shell-text-secondary px-1" role="status">
        {engine.message}
        {engine.engine.percent ? ` ${engine.engine.percent}%` : ""}
      </p>
    );
  }
  if (state !== "failed") return null;

  const repair = async () => {
    setBusy(true);
    const failed = await repairAgentEngine();
    setProblem(failed);
    if (!failed) {
      const now = await fetchAgentEngine();
      if (now) onChange(now);
    }
    setBusy(false);
  };
  return (
    <div className="px-1 flex items-center gap-2 flex-wrap" role="alert">
      <p className="text-xs text-shell-text-secondary">{problem ?? engine.message}</p>
      {engine.engine.reason !== "unsupported" && (
        <button
          type="button"
          className="text-xs text-accent underline underline-offset-2 min-h-11 px-2 disabled:opacity-50"
          disabled={busy}
          onClick={() => void repair()}
        >
          Repair
        </button>
      )}
    </div>
  );
}
