import { AlertTriangle } from "lucide-react";
import { PersonRow, useMenu } from "@/components/look";
import type { Decision } from "./types";
import { relativeTime } from "./format";

function agentName(agent: string): string {
  return agent.startsWith("@") ? agent : `@${agent}`;
}

export function DecisionRow({
  decision,
  selected,
  onOpen,
  menu,
}: {
  decision: Decision;
  selected: boolean;
  onOpen: () => void;
  menu: () => { label: string; action: () => void }[];
}) {
  const { bind, node } = useMenu(menu);
  const status =
    decision.status === "withdrawn"
      ? "Withdrawn"
      : decision.status === "superseded"
        ? "Replaced"
        : decision.status === "answered"
          ? "Answered"
          : decision.priority === "blocking"
            ? "Waiting · blocking"
            : "Waiting";
  return (
    <>
      <PersonRow
        {...bind}
        id={decision.id}
        name={decision.question}
        status={`${agentName(decision.from_agent)} · ${status} · ${relativeTime(decision.created_at)}`}
        icon={decision.priority === "blocking" ? AlertTriangle : undefined}
        problem={decision.priority === "blocking" && decision.status === "pending"}
        dot={decision.status === "pending"}
        selected={selected}
        onClick={onOpen}
      />
      {node}
    </>
  );
}
