import { HardDrive, MessageSquare } from "lucide-react";
import { PillButton } from "@/components/look";
import { type Agent, type DiskState } from "./types";
import { agentName } from "./agent-state";
import { CARD, DANGER_TEXT, WARN_TEXT } from "./look";

/** One card for every agent whose disk is nearly or wholly full. */
export function DiskWarnings({
  agents,
  diskStates,
  errors,
  onExpand,
  onAudit,
}: {
  agents: Agent[];
  diskStates: Record<string, DiskState>;
  errors: Record<string, string>;
  onExpand: (name: string, quotaGib: number) => void;
  onAudit: (name: string) => void;
}) {
  return (
    <>
      {agents.map((agent) => {
        const ds = diskStates[agent.name];
        if (!ds || ds.state === "ok") return null;
        const hard = ds.state === "hard";
        return (
          <div key={agent.name} role="alert" aria-label={`Disk quota warning for ${agentName(agent)}`} className={`${CARD} mb-2 flex shrink-0 flex-col gap-2 p-3`}>
            <p className={`m-0 text-[13px] font-semibold ${hard ? DANGER_TEXT : WARN_TEXT}`}>
              Disk quota {hard ? "full" : "warning"}: {agentName(agent)} at {ds.percent}% ({ds.used_gib}/{ds.quota_gib} GiB)
            </p>
            {errors[agent.name] && (
              <p role="alert" className={`m-0 text-[13px] ${DANGER_TEXT}`}>{errors[agent.name]}</p>
            )}
            <div className="flex flex-wrap gap-2">
              <PillButton icon={HardDrive} accessibleName={`Expand disk quota for ${agent.name} by 10 GB`} onClick={() => onExpand(agent.name, ds.quota_gib)}>
                Expand +10 GB
              </PillButton>
              <PillButton icon={MessageSquare} accessibleName={`Audit disk usage with ${agent.name}`} onClick={() => onAudit(agent.name)}>
                Audit with agent
              </PillButton>
            </div>
          </div>
        );
      })}
    </>
  );
}
