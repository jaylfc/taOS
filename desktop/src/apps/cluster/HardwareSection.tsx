import { Cpu } from "lucide-react";
import { Section, LabelValue } from "./parts";
import type { ClusterWorker } from "@/lib/cluster";

export function HardwareSection({ worker }: { worker: ClusterWorker }) {
  const hw = worker.hardware ?? {};
  const cpu = hw.cpu ?? {};
  return (
    <Section title="Hardware" icon={<Cpu size={14} className="text-blue-400" />}>
      <div className="grid grid-cols-2 md:grid-cols-3 gap-3">
        <LabelValue label="CPU Model" value={cpu.model || "\u2014"} />
        <LabelValue label="Arch" value={cpu.arch || "\u2014"} />
        <LabelValue label="Cores" value={cpu.cores ?? "\u2014"} />
        {cpu.soc && <LabelValue label="SoC" value={cpu.soc} />}
        <LabelValue
          label="RAM"
          value={hw.ram_mb ? `${(hw.ram_mb / 1024).toFixed(1)} GB` : "\u2014"}
        />
        {hw.board && <LabelValue label="Board" value={hw.board} />}
      </div>
    </Section>
  );
}
