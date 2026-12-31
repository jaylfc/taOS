import type { ActivityData, History } from "./types";
import { gpuList } from "./gpus";

export const SAMPLES = 60;

/** Adds one reading to the rings. A part with no reading gets no sample. */
export function addSample(history: History, data: ActivityData): History {
  const next: History = { ...history };
  const push = (key: string, v: number | null | undefined) => {
    if (typeof v !== "number" || Number.isNaN(v)) return;
    next[key] = [...(next[key] ?? []), v].slice(-SAMPLES);
  };
  push("cpu", data.cpu?.overall_percent);
  push("mem", data.memory?.percent);
  const npu = data.npu?.cores ?? [];
  if (npu.length) push("npu", npu.reduce((sum, c) => sum + (c.load_percent ?? 0), 0) / npu.length);
  gpuList(data).forEach((g, i) => {
    push(`gpu.${i}.load`, g.load?.load_percent);
    push(`gpu.${i}.vram`, g.vram_percent);
  });
  push("diskRead", data.disk?.io_rate?.read_bps);
  push("diskWrite", data.disk?.io_rate?.write_bps);
  const net = (data.network ?? []).filter((n) => n.name !== "lo");
  if (Array.isArray(data.network) && data.network.length) {
    push("netRx", net.reduce((sum, n) => sum + (n.rx_bps ?? 0), 0));
    push("netTx", net.reduce((sum, n) => sum + (n.tx_bps ?? 0), 0));
  }
  const zones = data.thermal ?? [];
  if (zones.length) push("temp", Math.max(...zones.map((z) => z.temp_c)));
  return next;
}
