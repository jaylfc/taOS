import { Zap } from "lucide-react";
import { Section, LabelValue } from "./parts";
import type { ClusterWorker } from "@/lib/cluster";

export function NpuSection({ worker }: { worker: ClusterWorker }) {
  const npu = worker.hardware?.npu ?? {};
  return (
    <Section title="NPU" icon={<Zap size={14} className="text-slate-400" />}>
      {npu.type && npu.type !== "none" ? (
        <div className="grid grid-cols-2 md:grid-cols-3 gap-3">
          <LabelValue label="Type" value={npu.type} />
          <LabelValue label="Device" value={npu.device || "\u2014"} />
          <LabelValue label="TOPS" value={npu.tops ?? "\u2014"} />
          <LabelValue label="Cores" value={npu.cores ?? "\u2014"} />
        </div>
      ) : (
        <p className="text-[11px] text-shell-text-tertiary italic">No NPU</p>
      )}
    </Section>
  );
}
