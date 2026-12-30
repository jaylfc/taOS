import { HardDrive } from "lucide-react";
import { Section, LabelValue } from "./parts";
import type { ClusterWorker } from "@/lib/cluster";

export function DiskSection({ worker }: { worker: ClusterWorker }) {
  const disk = worker.hardware?.disk ?? {};
  return (
    <Section title="Disk" icon={<HardDrive size={14} className="text-amber-400" />}>
      <div className="grid grid-cols-2 md:grid-cols-3 gap-3">
        <LabelValue label="Total" value={disk.total_gb ? `${disk.total_gb} GB` : "\u2014"} />
        <LabelValue label="Free" value={disk.free_gb ? `${disk.free_gb} GB` : "\u2014"} />
        <LabelValue label="Type" value={disk.type || "\u2014"} />
      </div>
    </Section>
  );
}
