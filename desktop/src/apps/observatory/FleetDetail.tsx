import type { ReactNode } from "react";
import { GroupCard } from "@/components/look";
import { Switch } from "@/components/ui";
import { CapStepper } from "./CapStepper";
import type { FleetAgent, PauseState } from "./types";
import { QUIET_TEXT, stateWord } from "./types";

export function FleetDetail({
  queue,
  agent,
  pause,
  laneCap,
  busy,
  onToggleLane,
  onSetLaneCap,
}: {
  /** The controls of the whole queue, where they belong on this page. */
  queue?: ReactNode;
  agent: FleetAgent | null;
  pause: PauseState;
  laneCap: number | null;
  busy: string | null;
  onToggleLane: (handle: string, paused: boolean) => void;
  onSetLaneCap: (handle: string, next: number | null) => void;
}) {
  const lanePaused = agent ? !!pause.lanes[agent.handle] : false;
  return (
    <div className="flex min-h-0 flex-1 flex-col gap-4 overflow-y-auto px-5 py-4">
      {queue}

      {agent ? (
        <GroupCard label={`Lane ${agent.handle}`}>
          <div className="flex w-full min-w-0 flex-col gap-1">
            <span className={`text-[13px] ${QUIET_TEXT}`}>Lane</span>
            <span className="text-sm font-medium text-shell-text [overflow-wrap:anywhere]">{agent.handle}</span>
          </div>
          <div className="flex w-full min-w-0 flex-col gap-1">
            <span className={`text-[13px] ${QUIET_TEXT}`}>Status</span>
            <span className="text-sm font-medium text-shell-text">
              {[agent.framework || null, lanePaused ? "Paused" : agent.holds ? "Working" : stateWord(agent.state)].filter(Boolean).join(" · ")}
            </span>
          </div>
          <div className="flex w-full min-w-0 flex-col gap-1">
            <span className={`text-[13px] ${QUIET_TEXT}`}>Current work</span>
            <span className="text-sm text-shell-text [overflow-wrap:anywhere]">{agent.holds?.title ?? agent.holds?.task_id ?? "No card held"}</span>
          </div>
          <div className="flex w-full flex-wrap items-center gap-3">
            <label className="flex min-h-11 min-w-0 flex-1 items-center justify-between gap-3 text-sm text-shell-text md:min-h-0">
              Pause this lane
              <Switch checked={lanePaused} disabled={busy === agent.handle} onCheckedChange={(v: boolean) => onToggleLane(agent.handle, v)} aria-label={`Pause lane ${agent.handle}`} />
            </label>
          </div>
          <div className="flex w-full flex-wrap items-center gap-3">
            <span className={`min-w-0 flex-1 text-sm ${QUIET_TEXT}`}>Limit for this lane</span>
            <CapStepper value={laneCap} busy={busy === `cap:${agent.handle}`} label={`${agent.handle} limit`} onChange={(n) => onSetLaneCap(agent.handle, n)} />
            {laneCap != null && (
              <button type="button" onClick={() => onSetLaneCap(agent.handle, null)} disabled={busy === `cap:${agent.handle}`} className="min-h-11 px-1 text-xs text-shell-text/70 transition-colors hover:text-shell-text disabled:opacity-40 md:min-h-0">Clear</button>
            )}
          </div>
        </GroupCard>
      ) : (
        <p className={`m-0 text-sm ${QUIET_TEXT}`}>Choose a lane to see its details.</p>
      )}
    </div>
  );
}
