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
 * - Always the machine's NAME, never its URL.
 * - Something running on the controller itself gets NO badge (renders null).
 * - Theme colours only (accent tokens, which adapt to light/dark themes).
 * - The visible text is the host name; screen readers get the full
 *   "Hosted on <name>" label via role="img" + aria-label.
 */
export type HostBadgeKind = "controller" | "worker" | "cloud";

export interface HostBadgeProps {
  /** Display name of the machine or provider (never a URL). */
  host: string;
  /** Where it runs. "controller" (and an empty name) renders nothing. */
  hostKind?: HostBadgeKind;
  className?: string;
}

export function HostBadge({ host, hostKind = "worker", className = "" }: HostBadgeProps) {
  const name = (host ?? "").trim();
  if (!name || hostKind === "controller") return null;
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
