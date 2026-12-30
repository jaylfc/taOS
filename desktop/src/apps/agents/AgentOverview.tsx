import { GroupCard } from "@/components/look";
import { type Agent, type DiskState } from "./types";
import { agentName } from "./agent-state";
import { useMachine } from "./use-machine";
import { QUIET_TEXT } from "./look";

/** The facts of one agent, one row each. */
export function AgentOverview({ agent, diskState, update }: { agent: Agent; diskState?: DiskState | null; update: boolean }) {
  const machine = useMachine();
  const facts: [string, string][] = [
    ["Runs on", machine(agent)],
    ["App", agent.framework ?? "Not set"],
    ["Model", agent.model ?? "Not set"],
    ["Memories", agent.vectors === undefined ? "Not counted yet" : agent.vectors.toLocaleString()],
    ["Name", agent.name],
  ];
  if (diskState) facts.push(["Disk", `${diskState.used_gib}/${diskState.quota_gib} GiB (${diskState.percent}%)`]);
  if (update) facts.push(["Framework update", "Available"]);
  return (
    <GroupCard label={`About ${agentName(agent)}`}>
      {facts.map(([label, value]) => (
        <div key={label} className="flex w-full min-w-0 flex-wrap items-baseline justify-between gap-x-4">
          <span className={`text-[13px] ${QUIET_TEXT}`}>{label}</span>
          <span className="min-w-0 text-sm font-medium [overflow-wrap:anywhere]">{value}</span>
        </div>
      ))}
    </GroupCard>
  );
}
