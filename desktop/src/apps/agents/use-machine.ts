import { machineLabel, useComputers } from "@/lib/machines";
import { type Agent } from "./types";

/** The machine an agent runs on; a row without identity (an older answer) keeps its host. */
export function useMachine() {
  const computers = useComputers();
  return (agent: Agent) =>
    agent.device_name || agent.is_controller ? machineLabel({ ...agent, name: undefined }, computers) : agent.host;
}
