import { MemoryStick } from "lucide-react";
import { Section } from "./parts";
import type { ClusterWorker } from "@/lib/cluster";

export function ModelsSection({ worker }: { worker: ClusterWorker }) {
  const models = worker.models ?? [];
  return (
    <Section
      title={`Models (${models.length})`}
      icon={<MemoryStick size={14} className="text-pink-400" />}
    >
      {models.length === 0 ? (
        <p className="text-[11px] text-shell-text-tertiary italic">No models loaded</p>
      ) : (
        <div className="flex flex-wrap gap-1">
          {models.map((m) => (
            <span
              key={`detail-m-${m}`}
              className="text-[10px] px-2 py-0.5 rounded-full bg-pink-500/15 text-pink-200 font-medium"
            >
              {m}
            </span>
          ))}
        </div>
      )}
    </Section>
  );
}
