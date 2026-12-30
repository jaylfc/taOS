import { Zap } from "lucide-react";
import { Section } from "./parts";
import type { ClusterWorker } from "@/lib/cluster";

export function CapabilitiesSection({ worker }: { worker: ClusterWorker }) {
  const capabilities = worker.capabilities ?? [];
  const activeSet = new Set(capabilities);
  const latentCaps = worker.tier_id
    ? (worker.potential_capabilities ?? []).filter((c) => !activeSet.has(c))
    : [];
  return (
    <Section
      title={`Capabilities (${capabilities.length} active${latentCaps.length > 0 ? ` · ${latentCaps.length} potential` : ""})`}
      icon={<Zap size={14} className="text-cyan-400" />}
    >
      {capabilities.length === 0 && latentCaps.length === 0 ? (
        <p className="text-[11px] text-shell-text-tertiary italic">No capabilities reported</p>
      ) : (
        <div className="space-y-2.5">
          {capabilities.length > 0 && (
            <div>
              <p className="text-[10px] uppercase tracking-wide text-shell-text-tertiary mb-1.5">
                Active capabilities
              </p>
              <div className="flex flex-wrap gap-1">
                {capabilities.map((c) => (
                  <span
                    key={`detail-cap-${c}`}
                    className="text-[10px] px-2 py-0.5 rounded-full bg-cyan-500/15 text-cyan-200 font-medium"
                    aria-label={`Current capability: ${c}`}
                  >
                    {c}
                  </span>
                ))}
              </div>
            </div>
          )}
          {latentCaps.length > 0 && (
            <div>
              <p className="text-[10px] uppercase tracking-wide text-shell-text-tertiary mb-1.5">
                Hardware can support
              </p>
              <div className="flex flex-wrap gap-1">
                {latentCaps.map((c) => (
                  <span
                    key={`detail-pot-${c}`}
                    className="text-[10px] px-2 py-0.5 rounded-full bg-white/[0.03] border border-white/10 text-shell-text-tertiary font-medium"
                    aria-label={`Potential capability: ${c}`}
                    title="Hardware can support this — install a model with this capability to enable it"
                  >
                    {c}
                  </span>
                ))}
              </div>
            </div>
          )}
        </div>
      )}
    </Section>
  );
}
