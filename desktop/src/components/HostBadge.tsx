/**
 * HostBadge — the one shared host badge (#760).
 *
 * Anything that runs on a cluster worker (or a cloud provider) rather than
 * on the controller itself must say so wherever it appears in the UI. This
 * component replaces the per-app chips that used to do it separately
 * (HOST_BADGE_CLASS spans in Models/DeployWizard/ModelPickerFlow, the
 * NodeBadge in AgentBrowsersApp, the Store's raw runtime-host text, the
 * Activity Loaded Models chip).
 *
 * Rules:
 * - Always the machine's NAME, never its URL, and never "local": "on taoscw1".
 *   A cloud provider is not a machine: its name stands alone.
 * - On the controller: no badge when the person sits at it, or when its name
 *   is not known (an older controller); otherwise "on <name>, Controller".
 * - The computer the person sits at reads "on <name>, this computer".
 * - Theme colours only (accent tokens, which adapt to light/dark themes).
 * - The visible text is "on <name>"; screen readers get the full
 *   "Hosted on <name>" label via role="img" + aria-label.
 */
import { isControllerRow, isHere, machineLabel, useComputers, type MachineRow } from "@/lib/machines";

export type HostBadgeKind = "controller" | "worker" | "cloud";

export interface HostBadgeProps {
  /** Display name of the machine or provider (never a URL). */
  host: string;
  /** Where it runs. */
  hostKind?: HostBadgeKind;
  /** The machine's row, when the caller has it: its fields decide, not the name. */
  row?: MachineRow;
  className?: string;
}

export function HostBadge({ host, hostKind = "worker", row, className = "" }: HostBadgeProps) {
  const computers = useComputers();
  const sent = (host ?? "").trim();
  if (!sent) return null;
  // One rule for what is the controller, from the row when there is one. Without a row only the
  // routing key "local" means it: a worker may be called "controller".
  const onController =
    hostKind !== "cloud" &&
    (typeof row?.is_controller === "boolean"
      ? row.is_controller
      : hostKind === "controller" || (row ? isControllerRow({ ...row, name: sent }) : sent === "local"));
  let name = sent;
  if (onController) {
    const controller = computers.controller;
    if (!controller?.device_name || computers.here?.is_controller) return null;
    name = machineLabel(controller, computers);
  } else if (row && hostKind === "worker" && isHere(row, computers)) {
    name = machineLabel(row, computers, sent);
  }
  const label =
    hostKind === "cloud" ? `Hosted by cloud provider ${name}` : `Hosted on ${name}`;
  return (
    <span
      role="img"
      aria-label={label}
      title={label}
      data-host-kind={hostKind}
      className={`inline-flex items-center shrink-0 whitespace-nowrap rounded-full border border-accent-line bg-accent-soft px-1.5 py-0.5 text-[9px] font-semibold text-accent-strong ${className}`}
    >
      {hostKind === "cloud" ? name : `on ${name}`}
    </span>
  );
}
