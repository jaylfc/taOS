import { CircuitBoard } from "lucide-react";
import { Section, LabelValue } from "./parts";
import type { ClusterWorker } from "@/lib/cluster";

export function GpuSection({ worker }: { worker: ClusterWorker }) {
  const gpu = worker.hardware?.gpu ?? {};
  const gpuFlags: string[] = [];
  if (gpu.cuda) gpuFlags.push("CUDA");
  if (gpu.rocm) gpuFlags.push("ROCm");
  if (gpu.vulkan) gpuFlags.push("Vulkan");
  if (gpu.metal) gpuFlags.push("Metal");
  if (gpu.opencl) gpuFlags.push("OpenCL");
  return (
    <Section title="GPU" icon={<CircuitBoard size={14} className="text-cyan-400" />}>
      {gpu.type && gpu.type !== "none" ? (
        <div className="space-y-2">
          <div className="grid grid-cols-2 md:grid-cols-3 gap-3">
            <LabelValue label="Type" value={gpu.type} />
            <LabelValue label="Model" value={gpu.model || "\u2014"} />
            <LabelValue
              label="VRAM"
              value={gpu.vram_mb ? `${(gpu.vram_mb / 1024).toFixed(1)} GB` : "\u2014"}
            />
          </div>
          {gpuFlags.length > 0 && (
            <div className="flex flex-wrap gap-1 pt-1">
              {gpuFlags.map((f) => (
                <span
                  key={`gpu-flag-${f}`}
                  className="text-[9px] px-1.5 py-0.5 rounded-full bg-cyan-500/15 text-cyan-200 font-medium"
                >
                  {f}
                </span>
              ))}
            </div>
          )}
        </div>
      ) : (
        <p className="text-[11px] text-shell-text-tertiary italic">No discrete GPU</p>
      )}
    </Section>
  );
}
