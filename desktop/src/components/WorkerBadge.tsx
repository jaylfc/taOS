/** The chip naming the machine a backend runs on (moved out of ProvidersApp). */
import { MachineLabel } from "@/components/MachineLabel";

export function WorkerBadge({ name, platform }: { name: string; platform?: string }) {
  const platformLabel = platform ? ` · ${platform}` : "";
  return (
    <span
      className="text-[10px] px-1.5 py-0.5 rounded-full font-medium bg-blue-500/20 text-blue-300 inline-flex items-center gap-1"
      title={`Backend on ${name === "local" ? "the controller" : `worker ${name}`}${platformLabel}`}
    >
      <svg width="8" height="8" viewBox="0 0 8 8" fill="none">
        <circle cx="4" cy="4" r="3" stroke="currentColor" strokeWidth="1.5" />
      </svg>
      <MachineLabel row={{ name }} />
    </span>
  );
}
