import type { ActivityData } from "./types";

export type GpuDisplay = ActivityData["gpus"][number];

/** The gpus array when there is one, else the single gpu block. */
export function gpuList(data: ActivityData): GpuDisplay[] {
  const { gpu, gpus, hardware } = data;
  if (gpus && gpus.length > 0) return gpus;
  return gpu?.type && gpu.type !== "none" ? [{ ...gpu, model: hardware.gpu?.model }] : [];
}

export interface Temperatures {
  cpu: number | null;
  gpu: number | null;
  npu: number | null;
  rest: ActivityData["thermal"];
}

/** Zone names are free form: a zone goes into a part's own line only when its
 *  name plainly says so. Every other zone stays in the Temperatures line. */
export function temperatures(zones: ActivityData["thermal"], gpuCount: number): Temperatures {
  const out: Temperatures = { cpu: null, gpu: null, npu: null, rest: [] };
  const picks = [["cpu", /^(cpu|soc|x86_pkg|k10temp)/i], ["npu", /^npu/i], ["gpu", /^gpu/i]] as const;
  const used = new Set<ActivityData["thermal"][number]>();
  for (const [part, pattern] of picks) {
    if (part === "gpu" && gpuCount !== 1) continue;
    const best = zones.filter((z) => pattern.test(z.name)).sort((a, b) => b.temp_c - a.temp_c)[0];
    if (best) {
      out[part] = best.temp_c;
      used.add(best);
    }
  }
  out.rest = zones.filter((z) => !used.has(z));
  return out;
}
