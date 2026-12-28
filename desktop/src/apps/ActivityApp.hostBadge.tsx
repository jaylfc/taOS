import { HostBadge } from "@/components/HostBadge";
import type { MachineRow } from "@/lib/machines";

// #760: the loaded-models list badges the machine a model is loaded on.
// A row says itself whether it is the controller's; an older one only by name.
export function ModelHostBadge({ host, row }: { host: string; row?: MachineRow }) {
  // A backend whose machine is not known gets no badge rather than a guess.
  if (row && row.device_id === null && row.is_controller === null) return null;
  return (
    <HostBadge
      host={host}
      row={row}
      hostKind={(row?.is_controller ?? host === "controller") ? "controller" : "worker"}
    />
  );
}
