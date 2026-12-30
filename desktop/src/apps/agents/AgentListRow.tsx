import { Bot } from "lucide-react";
import { PersonRow, avatarColor, useMenu } from "@/components/look";
import type { MenuItem } from "@/components/ContextMenu";
import { type Agent, type DiskState } from "./types";
import { agentName, agentState, STATE_WORD } from "./agent-state";
import { agentPicture } from "./agent-picture";
import { useMachine } from "./use-machine";

/** One agent in the side list: a row that opens it, with its menu. */
export function AgentListRow({
  agent,
  diskState,
  selected,
  onOpen,
  menu,
}: {
  agent: Agent;
  diskState?: DiskState | null;
  selected: boolean;
  onOpen: () => void;
  menu: () => MenuItem[];
}) {
  const machine = useMachine();
  const { bind, node } = useMenu(menu);
  const state = agentState(agent);
  const disk = diskState && diskState.state !== "ok" ? (diskState.state === "hard" ? "Disk full" : "Disk nearly full") : "";
  const framework = agent.framework && !["none", "generic"].includes(agent.framework) ? agent.framework : "";
  return (
    <>
      <PersonRow
        {...bind}
        id={agent.name}
        name={agentName(agent)}
        status={[STATE_WORD[state], disk, machine(agent)].filter(Boolean).join(" · ")}
        labels={framework ? [{ text: framework, tone: avatarColor(framework) }] : []}
        problem={state === "error" || diskState?.state === "hard"}
        color={agent.color}
        icon={Bot}
        picture={agentPicture(agent.emoji)}
        title={agent.model ? `${agentName(agent)}, ${agent.model}` : agentName(agent)}
        selected={selected}
        onClick={onOpen}
      />
      {node}
    </>
  );
}
