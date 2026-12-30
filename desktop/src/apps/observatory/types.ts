export interface HeldCard {
  task_id: string;
  project_id: string;
  title: string | null;
}

export interface FleetAgent {
  handle: string;
  state: string;
  framework?: string;
  holds: HeldCard | null;
}

export interface PauseState {
  global: boolean;
  lanes: Record<string, boolean>;
}

export interface FleetHealth {
  total: number;
  working: number;
  idle: number;
  stale: number;
  stale_handles: string[];
  status: "active" | "degraded" | "idle";
}

export const EMPTY_PAUSE: PauseState = { global: false, lanes: {} };

export const MAX_CAP = 50;

export function coerceCap(v: unknown): number | null {
  if (typeof v !== "number" || !Number.isFinite(v) || v <= 0) return null;
  return Math.min(MAX_CAP, Math.floor(v));
}

export function coerceLaneCaps(v: unknown): Record<string, number> {
  const out: Record<string, number> = {};
  if (v && typeof v === "object") {
    for (const [k, raw] of Object.entries(v as Record<string, unknown>)) {
      const c = coerceCap(raw);
      if (c != null) out[k] = c;
    }
  }
  return out;
}

export const QUIET_TEXT = "text-shell-text/70";

/** The controller's word for a lane without a card, written like the others. */
export function stateWord(state: string): string {
  return state ? state[0]!.toUpperCase() + state.slice(1) : "Idle";
}
