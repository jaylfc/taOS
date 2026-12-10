import { useCallback, useEffect, useRef, useState } from "react";

import { AgentPicker } from "./AgentPicker";
import {
  fanOutPrompt,
  estimateTokens,
  MIN_PANES,
  MAX_PANES,
  type AgentOption,
  type ComparePane,
  type PaneResult,
  type PaneSender,
} from "@/lib/compare";

export interface CompareViewProps {
  /** The panes (agents/models) to compare against; clamped to 2-4. */
  panes: ComparePane[];
  /** Agents offered by the per-pane picker (from /api/agents). */
  agents?: AgentOption[];
  /** One pane's send function: returns the streamed reply + metrics. */
  send: PaneSender;
  /** Optional initial prompt text. */
  initialPrompt?: string;
  /** Phone layout: horizontally swipeable full-width cards + pager dots. */
  phone?: boolean;
  /** Called when the pane list changes (add/remove/picker), so the parent
   *  can persist or re-clamp. */
  onPanesChange?: (panes: ComparePane[]) => void;
}

let paneCounter = 0;
function nextPaneId(): string {
  paneCounter += 1;
  return `pane-${Date.now()}-${paneCounter}`;
}

/**
 * Split-view agent comparison (taOS #137, tsk-rjy7r4 design round): one
 * shared prompt is fanned out to 2-4 agents in parallel. Each pane has an
 * agent picker, add/remove controls, and shows a live "thinking" state while
 * its send is in flight; answers fill on completion with a token count and
 * latency in the pane header. A failed pane stays readable with a retry.
 * On phones the panes become horizontally swipeable full-width cards with a
 * pager dot row. Client-side fan-out only; no server endpoint, no persistence.
 */
export function CompareView({
  panes: initialPanes,
  agents = [],
  send,
  initialPrompt = "",
  phone = false,
  onPanesChange,
}: CompareViewProps) {
  const [prompt, setPrompt] = useState(initialPrompt);
  const [panes, setPanes] = useState<ComparePane[]>(initialPanes.slice(0, MAX_PANES));
  const [results, setResults] = useState<Record<string, PaneResult>>({});
  const [running, setRunning] = useState(false);
  const [activeDot, setActiveDot] = useState(0);
  const scrollerRef = useRef<HTMLDivElement | null>(null);

  // Sync external pane changes (e.g. the hook's lazy agent load seeding the
  // first panes after mount) into the internal list. Only resets when the
  // external list actually differs, so internal add/remove/picker edits are
  // kept and the onPanesChange round-trip does not loop.
  useEffect(() => {
    setPanes((prev) => {
      const same =
        prev.length === initialPanes.length &&
        prev.every(
          (p, i) =>
            p.id === initialPanes[i]?.id && p.agent === initialPanes[i]?.agent,
        );
      return same ? prev : initialPanes.slice(0, MAX_PANES);
    });
  }, [initialPanes]);

  // Keep the parent in sync when panes change (add/remove/picker).
  useEffect(() => {
    onPanesChange?.(panes);
  }, [panes, onPanesChange]);

  const visiblePanes = panes.slice(0, MAX_PANES);

  const setPaneAgent = (paneId: string, agentName: string) => {
    setPanes((prev) =>
      prev.map((p) => (p.id === paneId ? { ...p, agent: agentName } : p)),
    );
  };

  const addPane = () => {
    setPanes((prev) => {
      if (prev.length >= MAX_PANES) return prev;
      // Prefer an agent not already used by a pane.
      const used = new Set(prev.map((p) => p.agent));
      const next = agents.find((a) => !used.has(a.name)) ?? agents[0];
      // The pane id identifies the agent's channel (matches the seeded panes,
      // which use the agent id), so the sender posts to the right channel.
      const id = next ? next.id : nextPaneId();
      return [...prev, { id, agent: next ? next.name : `Agent ${prev.length + 1}` }];
    });
  };

  const removePane = (paneId: string) => {
    setPanes((prev) => (prev.length <= MIN_PANES ? prev : prev.filter((p) => p.id !== paneId)));
    setResults((prev) => {
      const next = { ...prev };
      delete next[paneId];
      return next;
    });
  };

  /** Send the shared prompt to one pane and settle its live result. */
  const runPane = useCallback(
    async (pane: ComparePane, text: string) => {
      const t0 = Date.now();
      setResults((prev) => ({
        ...prev,
        [pane.id]: { paneId: pane.id, status: "thinking", content: "", tokens: 0, latencyMs: 0 },
      }));
      try {
        const r = await send(pane.id, text, pane);
        setResults((prev) => ({
          ...prev,
          [pane.id]: {
            paneId: pane.id,
            status: "done",
            content: r.content,
            tokens: r.tokens ?? estimateTokens(r.content),
            latencyMs: r.latencyMs ?? Date.now() - t0,
          },
        }));
      } catch (e) {
        setResults((prev) => ({
          ...prev,
          [pane.id]: {
            paneId: pane.id,
            status: "error",
            content: "",
            tokens: 0,
            latencyMs: Date.now() - t0,
            error: e instanceof Error ? e.message : String(e),
          },
        }));
      }
    },
    [send],
  );

  const handleSubmit = async () => {
    if (!prompt.trim() || running) return;
    setRunning(true);
    setResults({});
    // Fan out in parallel: each pane settles independently (thinking -> done
    // or error) via runPane; the sender resolves once its pane has settled so
    // fanOutPrompt's own bookkeeping does not race the per-pane state.
    await fanOutPrompt(prompt, visiblePanes, async (paneId, text, pane) => {
      await runPane(pane, text);
      const r = resultsRef.current[paneId];
      return {
        content: r?.content ?? "",
        tokens: r?.tokens ?? 0,
        latencyMs: r?.latencyMs ?? 0,
      };
    });
    setRunning(false);
  };

  // Mirror of the live results for the fan-out sender to read.
  const resultsRef = useRef<Record<string, PaneResult>>({});
  useEffect(() => {
    resultsRef.current = results;
  }, [results]);

  const retryPane = (pane: ComparePane) => {
    if (!prompt.trim() || running) return;
    void runPane(pane, prompt);
  };

  const scrollToDot = (index: number) => {
    setActiveDot(index);
    const el = scrollerRef.current;
    if (el) {
      const card = el.children[index] as HTMLElement | undefined;
      if (card) el.scrollTo({ left: card.offsetLeft, behavior: "smooth" });
    }
  };

  const resultFor = (paneId: string) => results[paneId];

  // Shared prompt composer. On desktop it sits above the panes; on phones it
  // is pinned to the BOTTOM (rendered after the swipeable cards + pager dots)
  // so the thumb reaches it without scrolling (design round, taOS #137).
  const composer = (
    <div className="flex shrink-0 items-center gap-2 border-t border-shell-border p-3" data-testid="compare-composer">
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
      {visiblePanes.length < MAX_PANES && (
        <button
          type="button"
          aria-label="Add pane"
          onClick={addPane}
          className="shrink-0 rounded-lg bg-shell-surface px-3 py-2 text-sm text-shell-text hover:bg-shell-surface-active"
        >
          + Pane
        </button>
      )}
    </div>
  );

  const renderPane = (pane: ComparePane) => {
    const r = resultFor(pane.id);
    const canRemove = visiblePanes.length > MIN_PANES;
    return (
      <div
        key={pane.id}
        className="flex h-full min-w-0 flex-col bg-shell-base"
        data-pane-id={pane.id}
        data-testid={`pane-${pane.id}`}
      >
        {/* Pane header: agent picker + remove ONLY (metrics moved to the footer
            so the picker keeps room for full names, lead msg 10293 fix 1). */}
        <div
          className="mb-2 flex items-center gap-2 border-b border-shell-border px-3 py-2"
          data-pane-header
        >
          <AgentPicker
            label={`Agent for pane ${pane.agent}`}
            value={pane.agent}
            options={agents}
            onSelect={(name) => setPaneAgent(pane.id, name)}
            triggerClassName="min-w-[140px] flex-1"
          />
          {canRemove && (
            <button
              type="button"
              aria-label="Remove pane"
              onClick={() => removePane(pane.id)}
              className="shrink-0 rounded-md px-2 py-1 text-sm text-shell-text-tertiary hover:bg-shell-surface-active"
            >
              &times;
            </button>
          )}
        </div>
        {/* Pane body: thinking / error+retry / content / waiting */}
        <div
          className="flex-1 overflow-y-auto px-3 py-2 text-sm text-shell-text"
          data-testid={`pane-stream-${pane.id}`}
        >
          {r?.status === "thinking" ? (
            <span className="text-shell-text-tertiary" data-testid={`pane-thinking-${pane.id}`}>
              Thinking...
            </span>
          ) : r?.status === "error" ? (
            <div className="flex flex-col gap-2">
              <span className="text-red-400" data-testid={`pane-error-${pane.id}`}>
                Error: {r.error}
              </span>
              <button
                type="button"
                aria-label="Retry"
                onClick={() => retryPane(pane)}
                className="self-start rounded-md bg-shell-surface px-3 py-1 text-sm text-shell-text hover:bg-shell-surface-active"
              >
                Retry
              </button>
            </div>
          ) : r?.status === "done" ? (
            r.content
          ) : (
            <span className="text-shell-text-tertiary">Waiting for the prompt...</span>
          )}
        </div>
        {/* Pane footer: token count + latency on one line (below the body). */}
        {r?.status === "done" && (
          <div
            className="shrink-0 border-t border-shell-border px-3 py-1.5"
            data-pane-footer
            data-testid={`pane-footer-${pane.id}`}
          >
            <span
              className="whitespace-nowrap text-[11px] text-shell-text-tertiary"
              data-testid={`pane-metrics-${pane.id}`}
            >
              {r.tokens} tokens · {r.latencyMs} ms
            </span>
          </div>
        )}
      </div>
    );
  };

  return (
    <div className="flex h-full min-h-0 flex-col" data-testid="compare-view">
      {!phone && composer}

      {phone ? (
        <>
          {/* Phone: horizontally swipeable full-width cards + pager dots */}
          <div
            ref={scrollerRef}
            className="flex flex-1 min-h-0 snap-x snap-mandatory overflow-x-auto overflow-y-hidden"
            data-testid="compare-phone-scroller"
            onScroll={(e) => {
              const el = e.currentTarget;
              const idx = Math.round(el.scrollLeft / Math.max(el.clientWidth, 1));
              if (idx !== activeDot) setActiveDot(idx);
            }}
          >
            {visiblePanes.map((pane) => (
              <div key={pane.id} className="w-full shrink-0 snap-start snap-always">
                {renderPane(pane)}
              </div>
            ))}
          </div>
          <div className="flex shrink-0 items-center justify-center gap-2 py-2" data-testid="compare-pager-dots">
            {visiblePanes.map((pane, i) => (
              <button
                key={pane.id}
                type="button"
                role="tab"
                aria-label={`Pane ${i + 1}`}
                aria-selected={i === activeDot}
                onClick={() => scrollToDot(i)}
                className={`h-2 w-2 rounded-full ${i === activeDot ? "bg-accent" : "bg-shell-surface-active"}`}
              />
            ))}
          </div>
          {composer}
        </>
      ) : (
        /* Desktop: side-by-side grid */
        <div
          className="grid flex-1 min-h-0 gap-px overflow-hidden bg-shell-border"
          style={{ gridTemplateColumns: `repeat(${Math.max(visiblePanes.length, MIN_PANES)}, minmax(0, 1fr))` }}
        >
          {visiblePanes.map(renderPane)}
        </div>
      )}
    </div>
  );
}

export { estimateTokens, MIN_PANES, MAX_PANES };