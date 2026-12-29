import { useState } from "react";
import { Bot, MessageSquare, MoreHorizontal, Pause, Play, RotateCw, Square } from "lucide-react";
import { Avatar, PillButton, RoundButton } from "@/components/look";
import { ContextMenu, type MenuItem } from "@/components/ContextMenu";
import { LatestVersion } from "@/lib/framework-api";
import { type Agent, type DiskState } from "./types";
import { agentName, agentState, neverSetUp, STATE_WORD } from "./agent-state";
import { agentPicture } from "./agent-picture";
import { useMachine } from "./use-machine";
import { DANGER_TEXT, GOOD_TEXT, QUIET_TEXT, WARN_TEXT } from "./look";

const STATE_TONE = { running: GOOD_TEXT, stopped: QUIET_TEXT, error: DANGER_TEXT, deploying: WARN_TEXT, paused: WARN_TEXT };

export const updateAvailable = (agent: Agent, latest: Record<string, LatestVersion>) => {
  const newest = agent.framework ? latest[agent.framework] : undefined;
  return Boolean(agent.framework_version_sha && newest && newest.sha !== agent.framework_version_sha);
};

/** Who the agent is, how it is, and what can be done with it now. */
export function AgentHeader({
  agent,
  diskState,
  latestByFramework,
  menu,
  onViewMessages,
  onResume,
  onStart,
  onStop,
  onRestart,
  onPause,
  busy = false,
}: {
  agent: Agent;
  diskState?: DiskState | null;
  latestByFramework: Record<string, LatestVersion>;
  menu: MenuItem[];
  onViewMessages: (name: string) => void;
  onResume: (name: string) => void;
  onStart: (name: string) => void;
  onStop: (name: string) => void;
  onRestart: (name: string) => void;
  onPause: (name: string) => void;
  /** A lifecycle request for this agent is in flight: disable its controls. */
  busy?: boolean;
}) {
  const [more, setMore] = useState<{ x: number; y: number } | null>(null);
  const machine = useMachine();
  const state = agentState(agent);
  const live = state !== "paused" && agent.status === "running";
  const n = agent.name;
  const broken = state === "error" && !neverSetUp(agent);
  return (
    <header className="flex flex-wrap items-center gap-x-4 gap-y-3">
      <div className="flex min-w-0 flex-[1_1_18rem] items-center gap-4">
        <Avatar id={n} size={64} color={agent.color} icon={Bot} picture={agentPicture(agent.emoji)} />
        <div className="min-w-0">
          <h2 className="m-0 truncate text-2xl font-bold leading-8 max-md:text-[22px]" title={agentName(agent)}>
            {agentName(agent)}
          </h2>
          <p className={`m-0 flex flex-wrap items-center gap-x-2 text-sm ${QUIET_TEXT}`}>
            <span aria-label={`Status: ${STATE_WORD[state]}`} className={`font-semibold ${STATE_TONE[state]}`}>
              {STATE_WORD[state]}
            </span>
            <span className="min-w-0 truncate">on {machine(agent)}</span>
            {updateAvailable(agent, latestByFramework) && (
              <span aria-label="framework update available" className={`font-semibold ${WARN_TEXT}`}>
                Update available
              </span>
            )}
            {diskState && diskState.state !== "ok" && (
              <span
                className={`font-semibold ${diskState.state === "hard" ? DANGER_TEXT : WARN_TEXT}`}
                aria-label={`Disk usage: ${diskState.used_gib}/${diskState.quota_gib} GiB (${diskState.percent}%)`}
              >
                {diskState.state === "hard" ? "Disk full" : "Disk nearly full"}
              </span>
            )}
          </p>
        </div>
      </div>
      <div role="group" aria-label={`Actions for ${agentName(agent)}`} className="flex flex-wrap items-center gap-2">
        {agent.status === "running" && (
          <PillButton variant="primary" icon={MessageSquare} accessibleName={`View messages for ${n}`} title="Messages" onClick={() => onViewMessages(n)}>
            Message
          </PillButton>
        )}
        {(state === "stopped" || broken) && (
          <PillButton variant="primary" icon={Play} accessibleName={`Start ${n}`} title="Start agent" disabled={busy} onClick={() => onStart(n)}>
            Start
          </PillButton>
        )}
        {state === "paused" && (
          <PillButton icon={Play} accessibleName={`Resume ${n}`} title="Resume agent" disabled={busy} onClick={() => onResume(n)}>
            Resume
          </PillButton>
        )}
        {broken && (
          <>
            <PillButton icon={RotateCw} accessibleName={`Restart ${n}`} title="Restart agent" disabled={busy} onClick={() => onRestart(n)}>
              Restart
            </PillButton>
            <PillButton icon={Square} danger accessibleName={`Stop ${n}`} title="Stop agent" disabled={busy} onClick={() => onStop(n)}>
              Stop
            </PillButton>
          </>
        )}
        {live && (
          <>
            <PillButton icon={Pause} accessibleName={`Pause ${n}`} title="Pause agent" disabled={busy} onClick={() => onPause(n)}>
              Pause
            </PillButton>
            <PillButton icon={RotateCw} accessibleName={`Restart ${n}`} title="Restart agent" disabled={busy} onClick={() => onRestart(n)}>
              Restart
            </PillButton>
            <PillButton icon={Square} danger accessibleName={`Stop ${n}`} title="Stop agent" disabled={busy} onClick={() => onStop(n)}>
              Stop
            </PillButton>
          </>
        )}
        <RoundButton
          icon={MoreHorizontal}
          label={`More actions for ${n}`}
          aria-haspopup="menu"
          onClick={(e) => {
            const box = e.currentTarget.getBoundingClientRect();
            setMore({ x: box.left, y: box.bottom + 4 });
          }}
        />
      </div>
      {more && <ContextMenu x={more.x} y={more.y} items={menu} onClose={() => setMore(null)} />}
    </header>
  );
}
