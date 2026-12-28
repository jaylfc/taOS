/**
 * Client-side fan-out for split-view agent comparison (taOS #137, tsk-rjy7r4).
 *
 * One prompt is sent to 2-4 agents/models in parallel and each pane tracks its
 * own streaming response, token count, and latency. This is the client-side
 * slice only: there is no server fan-out endpoint, and comparison sessions are
 * not persisted.
 */

export interface ComparePane {
  id: string;
  agent: string;
  /** Optional model override for the pane. */
  model?: string;
}

/** An agent offered by the per-pane picker (from /api/agents). */
export interface AgentOption {
  id: string;
  name: string;
}

export interface CompareResult {
  paneId: string;
  content: string;
  tokens: number;
  latencyMs: number;
  error?: string;
}

/** Per-pane live state: the result once settled, a thinking flag while the
 *  send is in flight, or an error with a retry affordance (design round). */
export interface PaneResult {
  paneId: string;
  status: "idle" | "thinking" | "done" | "error";
  content: string;
  tokens: number;
  latencyMs: number;
  error?: string;
}

/** One pane's send function: returns the streamed reply + metrics. */
export type PaneSender = (
  paneId: string,
  prompt: string,
  pane: ComparePane,
) => Promise<{ content: string; tokens: number; latencyMs: number }>;

/** Minimum / maximum panes the comparison mode supports. */
export const MIN_PANES = 2;
export const MAX_PANES = 4;

/** Approximate token count from text (~4 chars per token). */
export function estimateTokens(text: string): number {
  if (!text) return 0;
  return Math.max(1, Math.round(text.length / 4));
}

/** Clamp a requested pane list to the supported 2-4 range. */
export function clampPanes(panes: ComparePane[]): ComparePane[] {
  if (panes.length > MAX_PANES) return panes.slice(0, MAX_PANES);
  return panes;
}

/**
 * Fan one prompt out to N panes in parallel. Each pane's sender is invoked
 * once with the same prompt; results are returned in pane order. A pane that
 * throws is captured as an error result rather than rejecting the whole fan.
 */
export async function fanOutPrompt(
  prompt: string,
  panes: ComparePane[],
  send: PaneSender,
): Promise<CompareResult[]> {
  const clamped = clampPanes(panes);
  const settled = await Promise.all(
    clamped.map(async (pane): Promise<CompareResult> => {
      const started = Date.now();
      try {
        const r = await send(pane.id, prompt, pane);
        return {
          paneId: pane.id,
          content: r.content,
          tokens: r.tokens ?? estimateTokens(r.content),
          latencyMs: r.latencyMs ?? Date.now() - started,
        };
      } catch (e) {
        return {
          paneId: pane.id,
          content: "",
          tokens: 0,
          latencyMs: Date.now() - started,
          error: e instanceof Error ? e.message : String(e),
        };
      }
    }),
  );
  return settled;
}