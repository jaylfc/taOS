import { Cpu, Zap, MemoryStick, CircuitBoard, HardDrive } from "lucide-react";
import { Card, CardContent } from "@/components/ui";
import { formatBytes, formatMb } from "./format";
import { LoadBar } from "./LoadBar";
import type { ActivityData } from "./types";

export function HardwareCards({ data }: { data: ActivityData }) {
  const { hardware, cpu, memory, npu, gpu, gpus, zram, disk } = data;

  // Use gpus array if available, otherwise fall back to single gpu
  // gpus[] includes model, but gpu doesn't; widen the type for the fallback case
  type GpuDisplay = {
    type?: string;
    model?: string;
    load: { load_percent: number | null; freq_hz: number | null; freq_max_hz?: number | null } | null;
    vram_percent: number | null;
    vram_used_mb: number | null;
    vram_total_mb: number | null;
    shared_memory?: boolean;
  };
  const gpuList: GpuDisplay[] = (gpus && gpus.length > 0)
    ? gpus
    : (gpu.type && gpu.type !== "none" ? [{ ...gpu, model: hardware.gpu?.model }] : []);

  return (
    <>
        {/* CPU */}
        <Card className="col-span-12 md:col-span-6 p-4">
          <CardContent className="p-0">
            <div className="flex items-center justify-between mb-3">
              <div className="flex items-center gap-2">
                <Cpu size={14} className="text-blue-400" />
                <h3 className="text-xs font-semibold text-shell-text">CPU</h3>
              </div>
              <span className="text-[10px] text-shell-text-tertiary">
                {cpu.overall_percent.toFixed(0)}% overall
                {cpu.load_avg && ` \u00b7 ${cpu.load_avg.map((v) => v.toFixed(2)).join(" ")}`}
              </span>
            </div>
            <div className="space-y-1.5">
              {cpu.cores.map((core) => (
                <LoadBar
                  key={core.core}
                  label={`C${core.core}${core.freq_khz ? ` ${(core.freq_khz / 1000000).toFixed(1)}G` : ""}`}
                  value={core.load_percent}
                />
              ))}
            </div>
          </CardContent>
        </Card>

        {/* NPU -- only when one is actually present. type "none" (or absent)
            means no NPU, so the whole card is hidden rather than showing a
            debugfs-permission message on hardware that has no NPU at all. */}
        {npu.type && npu.type !== "none" && (
          <Card className="col-span-12 md:col-span-6 p-4">
            <CardContent className="p-0">
              <div className="flex items-center justify-between mb-3">
                <div className="flex items-center gap-2">
                  <Zap size={14} className="text-slate-400" />
                  <h3 className="text-xs font-semibold text-shell-text">NPU</h3>
                </div>
                <span className="text-[10px] text-shell-text-tertiary">
                  {npu.type ?? "Unknown"}
                  {npu.tops && ` \u00b7 ${npu.tops} TOPS`}
                  {npu.freq_hz && ` \u00b7 ${(npu.freq_hz / 1e9).toFixed(2)} GHz`}
                </span>
              </div>
              {npu.cores && npu.cores.length > 0 ? (
                <div className="space-y-1.5">
                  {npu.cores.map((core) => (
                    <LoadBar key={core.core} label={`Core ${core.core}`} value={core.load_percent} />
                  ))}
                </div>
              ) : (
                <p className="text-xs text-shell-text-tertiary">
                  Per-core stats require debugfs access.{" "}
                  <span className="text-shell-text-secondary">Run as root or grant cap_dac_read_search.</span>
                </p>
              )}
            </CardContent>
          </Card>
        )}

        {/* Memory */}
        <Card className="col-span-12 md:col-span-6 lg:col-span-4 p-4">
          <CardContent className="p-0">
            <div className="flex items-center justify-between mb-3">
              <div className="flex items-center gap-2">
                <MemoryStick size={14} className="text-emerald-400" />
                <h3 className="text-xs font-semibold text-shell-text">Memory</h3>
              </div>
            </div>
            <LoadBar label="RAM" value={memory.percent} />
            <p className="text-[10px] text-shell-text-tertiary mt-1">
              {formatMb(memory.used_mb)} / {formatMb(memory.total_mb)}
            </p>
            {memory.swap_total_mb > 0 && (
              <>
                <div className="mt-3">
                  <LoadBar label="Swap" value={memory.swap_percent} />
                </div>
                <p className="text-[10px] text-shell-text-tertiary mt-1">
                  {formatMb(memory.swap_used_mb)} / {formatMb(memory.swap_total_mb)}
                </p>
              </>
            )}
            {zram.length > 0 && (
              <div className="mt-3 pt-2 border-t border-white/5">
                <p className="text-[10px] text-shell-text-tertiary mb-1">ZRAM compression</p>
                {zram.map((z) => (
                  <div key={z.device} className="flex items-center justify-between text-[10px]">
                    <span className="text-shell-text-secondary">{z.device}</span>
                    <span className="text-shell-text-tertiary">
                      {formatMb(z.compr_mb)} ← {formatMb(z.orig_mb)} ({z.ratio.toFixed(1)}×)
                    </span>
                  </div>
                ))}
              </div>
            )}
          </CardContent>
        </Card>

        {/* GPUs - one card per GPU */}
        {gpuList.map((gpuItem, idx) => (
          <Card key={`gpu-${idx}`} className="col-span-12 md:col-span-6 lg:col-span-4 p-4">
            <CardContent className="p-0">
              <div className="flex items-center justify-between mb-3">
                <div className="flex items-center gap-2">
                  <CircuitBoard size={14} className="text-cyan-400" />
                  <h3 className="text-xs font-semibold text-shell-text">
                    GPU {gpuList.length > 1 ? idx + 1 : ""}
                  </h3>
                </div>
                <span className="text-[10px] text-shell-text-tertiary">
                  {gpuItem.type}{gpuItem.model && ` — ${gpuItem.model}`}
                </span>
              </div>
              {gpuItem.load && (
                <>
                  <LoadBar label="Load" value={gpuItem.load.load_percent} />
                  {gpuItem.load.freq_hz && (
                    <p className="text-[10px] text-shell-text-tertiary mt-1">
                      {`${(gpuItem.load.freq_hz / 1e6).toFixed(0)} MHz`}
                      {gpuItem.load.freq_max_hz != null && ` · max ${(gpuItem.load.freq_max_hz / 1e6).toFixed(0)} MHz`}
                    </p>
                  )}
                </>
              )}
              {gpuItem.vram_percent !== null && (
                <div className="mt-2">
                  <LoadBar label="VRAM" value={gpuItem.vram_percent} />
                  <p className="text-[10px] text-shell-text-tertiary mt-1">
                    {formatMb(gpuItem.vram_used_mb)} / {formatMb(gpuItem.vram_total_mb)}
                  </p>
                </div>
              )}
              {gpuItem.shared_memory && (
                <p className="text-xs text-shell-text-tertiary">Shares system memory</p>
              )}
              {!gpuItem.load && gpuItem.vram_percent === null && !gpuItem.shared_memory && (
                <p className="text-xs text-shell-text-tertiary">Stats unavailable</p>
              )}
            </CardContent>
          </Card>
        ))}

        {/* Disk */}
        <Card className="col-span-12 md:col-span-6 lg:col-span-4 p-4">
          <CardContent className="p-0">
            <div className="flex items-center justify-between mb-3">
              <div className="flex items-center gap-2">
                <HardDrive size={14} className="text-amber-400" />
                <h3 className="text-xs font-semibold text-shell-text">Disk</h3>
              </div>
            </div>
            <LoadBar label="Used" value={disk.usage_percent} />
            <p className="text-[10px] text-shell-text-tertiary mt-1">
              {disk.used_gb} / {disk.total_gb} GB
            </p>
            <div className="mt-3 pt-2 border-t border-white/5 space-y-0.5 text-[10px]">
              <div className="flex justify-between">
                <span className="text-shell-text-tertiary">Read</span>
                <span className="text-shell-text-secondary tabular-nums">{formatBytes(disk.io_rate.read_bps)}</span>
              </div>
              <div className="flex justify-between">
                <span className="text-shell-text-tertiary">Write</span>
                <span className="text-shell-text-secondary tabular-nums">{formatBytes(disk.io_rate.write_bps)}</span>
              </div>
            </div>
          </CardContent>
        </Card>
    </>
  );
}
