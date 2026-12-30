import { CircleDot } from "lucide-react";
import { PersonRow, useMenu } from "@/components/look";
import type { MenuItem } from "@/components/ContextMenu";
import { stateWord, type FleetAgent } from "./types";

export function LaneRow({
  agent,
  selected,
  paused,
  onSelect,
  menu,
}: {
  agent: FleetAgent;
  selected: boolean;
  paused: boolean;
  onSelect: () => void;
  menu: () => MenuItem[];
}) {
  const { bind, node } = useMenu(menu);
  const state = paused ? "Paused" : agent.holds ? "Working" : stateWord(agent.state);
  const detail = agent.holds?.title ?? agent.holds?.task_id ?? "";
  const status = [agent.framework || null, state, detail || null].filter(Boolean).join(" · ");
  return (
    <>
      <PersonRow
        {...bind}
        id={agent.handle}
        name={agent.handle}
        status={status}
        attention={paused}
        problem={false}
        selected={selected}
        onClick={onSelect}
        icon={CircleDot}
      />
      {node}
    </>
  );
}
