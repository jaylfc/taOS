import { Monitor } from "lucide-react";
import { Section, LabelValue } from "./parts";
import type { ClusterWorker } from "@/lib/cluster";

export function OsSection({ worker }: { worker: ClusterWorker }) {
  const os = worker.hardware?.os ?? {};
  return (
    <Section title="Operating System" icon={<Monitor size={14} className="text-emerald-400" />}>
      <div className="grid grid-cols-2 md:grid-cols-3 gap-3">
        <LabelValue label="Distro" value={os.distro || "\u2014"} />
        <LabelValue label="Version" value={os.version || "\u2014"} />
        <LabelValue label="Kernel" value={os.kernel || "\u2014"} />
      </div>
    </Section>
  );
}
