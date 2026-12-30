import { AlertCircle, CircleDot, Pause, Play } from "lucide-react";
import { GroupCard, PillButton } from "@/components/look";
import { CapStepper } from "./CapStepper";
import type { FleetHealth, PauseState } from "./types";
import { QUIET_TEXT } from "./types";

export interface QueueControlsProps {
  health: FleetHealth | null;
  pause: PauseState;
  cap: number | null;
  busy: string | null;
  steerError: string | null;
  onDismissError: () => void;
  onToggleGlobal: () => void;
  onSetGlobalCap: (next: number | null) => void;
}

/** What steers the whole fleet. On a phone it stands on the first page, so the
 *  queue can be stopped without a lane being there to open. */
export function QueueControls({
  health, pause, cap, busy, steerError, onDismissError, onToggleGlobal, onSetGlobalCap,
}: QueueControlsProps) {
  return (
    <>
      <div className="flex flex-wrap items-center gap-2">
        <PillButton
          icon={pause.global ? Play : Pause}
          variant={pause.global ? "primary" : "tint"}
          onClick={onToggleGlobal}
          disabled={busy === "global"}
          aria-pressed={pause.global}
        >
          {pause.global ? "Resume queue" : "Pause queue"}
        </PillButton>
        {health && health.total > 0 && (
          <span
            className={[
              "flex items-center gap-1.5 rounded-full px-2.5 py-1 text-xs font-medium",
              health.status === "degraded" ? "bg-shell-danger/10 text-shell-danger" : health.status === "active" ? "bg-accent-soft text-accent" : "bg-shell-surface-active text-shell-text-secondary",
            ].join(" ")}
            aria-label={`Fleet ${health.status}: ${health.working} working, ${health.idle} idle, ${health.stale} stale`}
            title={`${health.working} working, ${health.idle} idle, ${health.stale} stale`}
          >
            <CircleDot size={11} className="shrink-0" />
            {health.status === "degraded" ? `${health.stale} stale` : `${health.working}/${health.total} active`}
          </span>
        )}
      </div>

      {pause.global && (
        <div className="flex items-center gap-2 rounded-[14px] bg-[color-mix(in_srgb,var(--color-shell-hue-orange)_12%,transparent)] px-4 py-3 text-sm text-[var(--color-shell-hue-orange)]" role="status">
          <Pause size={14} className="shrink-0" />
          Dispatch is paused. Work already running will finish. No new cards are taken.
        </div>
      )}
      {steerError && (
        <div className="flex items-center gap-2 rounded-[14px] bg-shell-danger/10 px-4 py-3 text-sm text-shell-danger" role="alert">
          <AlertCircle size={14} className="shrink-0" />
          <span className="min-w-0 flex-1 [overflow-wrap:anywhere]">{steerError}</span>
          <button type="button" onClick={onDismissError} className="shrink-0 min-h-11 px-1 text-xs underline-offset-2 hover:underline md:min-h-0">Dismiss</button>
        </div>
      )}

      <GroupCard label="Queue settings">
        <div className="flex w-full flex-wrap items-center gap-3">
          <span className={`min-w-0 flex-1 text-sm ${QUIET_TEXT}`}>Concurrency cap</span>
          <CapStepper value={cap} busy={busy === "cap"} label="concurrency cap" onChange={onSetGlobalCap} />
          {cap != null && (
            <button type="button" onClick={() => onSetGlobalCap(null)} disabled={busy === "cap"} className="min-h-11 px-1 text-xs text-shell-text/70 transition-colors hover:text-shell-text disabled:opacity-40 md:min-h-0">Clear</button>
          )}
        </div>
        <p className={`m-0 w-full text-[13px] ${QUIET_TEXT}`}>The most cards the fleet can hold at once.</p>
      </GroupCard>
    </>
  );
}
