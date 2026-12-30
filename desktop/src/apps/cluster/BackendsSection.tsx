import { Server } from "lucide-react";
import { Section } from "./parts";
import type { ClusterWorker } from "@/lib/cluster";
import { normalizeBackendName } from "@/lib/cluster";

export function BackendsSection({ worker }: { worker: ClusterWorker }) {
  const backends = worker.backends ?? [];
  return (
    <Section title={`Backends (${backends.length})`} icon={<Server size={14} className="text-sky-400" />}>
      {backends.length === 0 ? (
        <p className="text-[11px] text-shell-text-tertiary italic">No backends reported</p>
      ) : (
        <div className="space-y-2">
          {backends.map((b, i) => (
            <div
              key={`detail-b-${i}`}
              className="p-2 rounded-md bg-white/[0.02] border border-white/5"
            >
              <div className="flex items-center justify-between gap-2">
                <span className="text-[12px] font-medium text-shell-text truncate">
                  {normalizeBackendName(b.name ?? b.type ?? "backend")}
                </span>
                {b.type && (
                  <span className="text-[10px] text-shell-text-tertiary">{b.type}</span>
                )}
              </div>
              {(b.runtime || b.runtime_version) && (
                <div className="text-[10px] text-shell-text-tertiary mt-0.5">
                  {b.runtime} {b.runtime_version}
                </div>
              )}
              {Array.isArray(b.capabilities) && b.capabilities.length > 0 && (
                <div className="mt-1 flex flex-wrap gap-1">
                  {b.capabilities.map((c) => (
                    <span
                      key={`b-${i}-cap-${c}`}
                      className="text-[9px] px-1.5 py-0.5 rounded-full bg-cyan-500/15 text-cyan-200 font-medium"
                    >
                      {c}
                    </span>
                  ))}
                </div>
              )}
              {Array.isArray(b.models) && b.models.length > 0 && (
                <div className="mt-1.5 text-[10px] text-shell-text-tertiary">
                  {b.models.length} model{b.models.length === 1 ? "" : "s"}:{" "}
                  {b.models
                    .map((m) => m.name ?? m.id ?? "")
                    .filter(Boolean)
                    .slice(0, 4)
                    .join(", ")}
                  {b.models.length > 4 ? "\u2026" : ""}
                </div>
              )}
            </div>
          ))}
        </div>
      )}
    </Section>
  );
}
