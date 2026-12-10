import { useState } from "react";

import {
  fanOutPrompt,
  estimateTokens,
  MIN_PANES,
  MAX_PANES,
  type ComparePane,
  type CompareResult,
  type PaneSender,
} from "@/lib/compare";

export interface CompareViewProps {
  /** The panes (agents/models) to compare against; clamped to 2-4. */
  panes: ComparePane[];
  /** One pane's send function: returns the streamed reply + metrics. */
  send: PaneSender;
  /** Optional initial prompt text. */
  initialPrompt?: string;
}

/**
 * Split-view agent comparison (taOS #137, tsk-rjy7r4): one shared prompt is
 * fanned out to 2-4 agents in parallel and each pane shows its own streaming
 * response with a token count and latency. Client-side fan-out only; no
 * server endpoint, no session persistence.
 */
export function CompareView({ panes, send, initialPrompt = "" }: CompareViewProps) {
  const [prompt, setPrompt] = useState(initialPrompt);
  const [results, setResults] = useState<CompareResult[]>([]);
  const [running, setRunning] = useState(false);

  const visiblePanes = panes.slice(0, MAX_PANES);

  const handleSubmit = async () => {
    if (!prompt.trim() || running) return;
    setRunning(true);
    setResults([]);
    try {
      const fan = await fanOutPrompt(prompt, visiblePanes, send);
      setResults(fan);
    } finally {
      setRunning(false);
    }
  };

  const resultFor = (paneId: string) => results.find((r) => r.paneId === paneId);

  return (
    <div className="flex h-full flex-col" data-testid="compare-view">
      {/* Shared prompt composer */}
      <div className="flex items-center gap-2 border-b border-shell-border p-3">
        <input
          type="text"
          aria-label="Prompt"
          value={prompt}
          onChange={(e) => setPrompt(e.target.value)}
          placeholder="Send one prompt to every pane..."
          className="flex-1 rounded-lg bg-shell-surface px-3 py-2 text-sm text-shell-text placeholder:text-shell-text-tertiary"
        />
        <button
          type="button"
          onClick={handleSubmit}
          disabled={running || !prompt.trim()}
          className="rounded-lg bg-accent px-4 py-2 text-sm font-medium text-white disabled:opacity-50"
        >
          {running ? "Comparing..." : "Compare"}
        </button>
      </div>

      {/* Side-by-side panes */}
      <div
        className="grid flex-1 gap-px overflow-hidden bg-shell-border"
        style={{ gridTemplateColumns: `repeat(${Math.max(visiblePanes.length, MIN_PANES)}, minmax(0, 1fr))` }}
      >
        {visiblePanes.map((pane) => {
          const r = resultFor(pane.id);
          return (
            <div key={pane.id} className="flex flex-col bg-shell-base p-3" data-pane-id={pane.id}>
              <div className="mb-2 flex items-center justify-between">
                <span className="text-sm font-medium text-shell-text">{pane.agent}</span>
                {r && !r.error && (
                  <span className="text-[11px] text-shell-text-tertiary" data-testid={`pane-metrics-${pane.id}`}>
                    {r.tokens} tokens - {r.latencyMs}ms
                  </span>
                )}
              </div>
              <div className="flex-1 overflow-y-auto text-sm text-shell-text" data-testid={`pane-stream-${pane.id}`}>
                {r?.error ? (
                  <span className="text-red-400">Error: {r.error}</span>
                ) : r ? (
                  r.content
                ) : (
                  <span className="text-shell-text-tertiary">Waiting for the prompt...</span>
                )}
              </div>
            </div>
          );
        })}
      </div>
    </div>
  );
}

export { estimateTokens, MIN_PANES, MAX_PANES };