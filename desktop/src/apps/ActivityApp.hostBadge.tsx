import { HostBadge } from "@/components/HostBadge";

// #760: the loaded-models list badges the machine a model is loaded on.
// The controller is the local machine; anything else is a cluster worker.
export function ModelHostBadge({ host }: { host: string }) {
  return (
    <HostBadge
      host={host}
      hostKind={host === "controller" ? "controller" : "worker"}
    />
  );
}
