import { machineName, machineLabel, useComputers, type MachineRow } from "@/lib/machines";
import { StatusPill, DeviceBadge } from "./parts";
import type { ClusterWorker } from "@/lib/cluster";
import { workerStatus, workerHardwareSummary, workerShortIp, normalizeBackendName } from "@/lib/cluster";

export function WorkerListCard({
  worker,
  selected,
  onSelect,
}: {
  worker: ClusterWorker;
  selected: boolean;
  onSelect: () => void;
}) {
  const status = workerStatus(worker);
  const isDevice = worker.kind === "device";
  const computers = useComputers();
  const shown = machineName(worker as MachineRow, computers, worker.name);
  const backends = worker.backends ?? [];
  const capabilities = worker.capabilities ?? [];
  const activeSet = new Set(capabilities);
  const latentCaps = worker.tier_id
    ? (worker.potential_capabilities ?? []).filter((c) => !activeSet.has(c))
    : [];
  return (
    <button
      type="button"
      onClick={onSelect}
      aria-pressed={selected}
      aria-label={`Select worker ${shown}`}
      className={`w-full text-left p-2.5 rounded-lg border transition-colors ${
        selected
          ? "border-accent/50 bg-accent/10"
          : "border-white/5 bg-white/[0.02] hover:bg-white/[0.04]"
      }`}
    >
      <div className="flex items-center justify-between gap-2 mb-1">
        <div className="flex items-center gap-1.5 min-w-0">
          <span className="text-[12px] font-semibold text-shell-text truncate">
            {machineLabel(worker as MachineRow, computers, worker.name)}
          </span>
          <span className="text-[10px] text-shell-text-tertiary">
            {"\u00b7"} {workerShortIp(worker)}
          </span>
        </div>
        <div className="flex items-center gap-1 shrink-0">
          {isDevice && <DeviceBadge />}
          <StatusPill status={status} />
        </div>
      </div>
      {isDevice ? null : (
        <>
          <div className="text-[10px] text-shell-text-tertiary truncate">
            {workerHardwareSummary(worker)}
          </div>
          <div className="mt-1.5 flex flex-wrap gap-1">
            {backends.length === 0 ? (
              <span className="text-[9px] text-shell-text-tertiary italic">No backends loaded</span>
            ) : (
              backends.slice(0, 4).map((b, i) => (
                <span
                  key={`${worker.name}-lb-${i}`}
                  className="text-[9px] px-1.5 py-0.5 rounded-full bg-sky-500/15 text-sky-200 font-medium"
                >
                  {normalizeBackendName(b.name ?? b.type ?? "backend")}
                </span>
              ))
            )}
            {capabilities.slice(0, 4).map((c) => (
              <span
                key={`${worker.name}-lc-${c}`}
                className="text-[9px] px-1.5 py-0.5 rounded-full bg-cyan-500/15 text-cyan-200 font-medium"
                aria-label={`Current capability: ${c}`}
              >
                {c}
              </span>
            ))}
            {latentCaps.slice(0, 3).map((c) => (
              <span
                key={`${worker.name}-lp-${c}`}
                className="text-[9px] px-1.5 py-0.5 rounded-full bg-white/[0.03] border border-white/10 text-shell-text-tertiary font-medium"
                aria-label={`Potential capability: ${c}`}
                title="Hardware can support this — install a model with this capability to enable it"
              >
                {c}
              </span>
            ))}
            {latentCaps.length > 3 && (
              <span
                className="text-[9px] px-1.5 py-0.5 rounded-full bg-white/[0.03] border border-white/10 text-shell-text-tertiary font-medium"
                aria-label={`${latentCaps.length - 3} more potential capabilities`}
              >
                +{latentCaps.length - 3} more
              </span>
            )}
          </div>
        </>
      )}
    </button>
  );
}
