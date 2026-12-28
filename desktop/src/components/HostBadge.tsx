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
 * - Always the machine's NAME, never its URL, and never "local".
 * - On the controller: no badge when the person sits at it, or when its name
 *   is not known (an older controller); otherwise "<name>, Controller".
 * - The computer the person sits at reads "<name>, this computer".
 * - Theme colours only (accent tokens, which adapt to light/dark themes).
 * - The visible text is the host name; screen readers get the full
 *   "Hosted on <name>" label via role="img" + aria-label.
 */
import { machineLabel, useComputers } from "@/lib/machines";

export type HostBadgeKind = "controller" | "worker" | "cloud";

export interface HostBadgeProps {
  /** Display name of the machine or provider (never a URL). */
  host: string;
  /** Where it runs. */
  hostKind?: HostBadgeKind;
  className?: string;
}

export function HostBadge({ host, hostKind = "worker", className = "" }: HostBadgeProps) {
  const computers = useComputers();
  const sent = (host ?? "").trim();
  if (!sent) return null;
  const onController = hostKind === "controller" || (hostKind === "worker" && sent === "local");
  let name = sent;
  if (onController) {
    const controller = computers.controller;
    if (!controller?.device_name || computers.here?.is_controller) return null;
    name = machineLabel(controller, computers);
  } else if (hostKind === "worker" && computers.here?.is_controller === false && computers.here.device_name === sent) {
    // A worker's name is its pairing key's primary key, so it names one row.
    name = machineLabel(computers.here, computers);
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
      {name}
    </span>
  );
}
