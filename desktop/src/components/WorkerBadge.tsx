/** The chip naming the machine a backend runs on (moved out of ProvidersApp). */
import { isControllerRow, machineLabel, useComputers, type MachineRow } from "@/lib/machines";

export function WorkerBadge({ name, platform, row }: { name: string; platform?: string; row?: MachineRow }) {
  const computers = useComputers();
  // The provider's identity fields, when it has them, decide which machine this is.
  const machine: MachineRow = {
    name,
    platform,
    ...(row && "is_controller" in row
      ? { device_id: row.device_id, device_name: row.device_name, is_controller: row.is_controller }
      : {}),
  };
  const label = machineLabel(machine, computers);
  const platformLabel = platform ? ` · ${platform}` : "";
  return (
    <span
      className="text-[10px] px-1.5 py-0.5 rounded-full font-medium bg-blue-500/20 text-blue-300 inline-flex items-center gap-1"
      title={`Backend on ${isControllerRow(machine) ? label : `worker ${label}`}${platformLabel}`}
    >
      <svg width="8" height="8" viewBox="0 0 8 8" fill="none">
        <circle cx="4" cy="4" r="3" stroke="currentColor" strokeWidth="1.5" />
      </svg>
      {label}
    </span>
  );
}
