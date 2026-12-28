/** A machine's name with "Controller" / "this computer" beside it. */
import { machineLabel, useComputers, type MachineRow } from "@/lib/machines";

export function MachineLabel({ row, fallback }: { row: MachineRow; fallback?: string }) {
  return <>{machineLabel(row, useComputers(), fallback)}</>;
}

/** The `<option>`s of an install target picker: the value stays the routing key. */
export function TargetOptions({ targets }: { targets: readonly (MachineRow & { name: string; label: string })[] }) {
  const computers = useComputers();
  return (
    <>
      {targets.map((t) => (
        <option key={t.name} value={t.name}>
          {machineLabel(t, computers, t.label)}
        </option>
      ))}
    </>
  );
}
