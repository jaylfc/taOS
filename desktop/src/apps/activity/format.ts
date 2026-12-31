/**
 * Shorten a raw CPU model string into a clean display name.
 * "Intel(R) Core(TM) i5-10600 CPU @ 3.30GHz" → "Intel Core i5-10600"
 */
export function shortCpuName(model: string | undefined | null): string {
  if (!model) return "";
  return model
    .replace(/\(R\)|\(TM\)|\(r\)|\(tm\)/g, "")
    .replace(/\s+CPU\s+@.*$/i, "")
    .replace(/\s+@\s+.*$/, "")
    .replace(/\s+/g, " ")
    .trim();
}

export interface HwShape {
  cpu?: { model?: string; arch?: string; cores?: number; soc?: string };
  gpu?: { type?: string; model?: string; vram_mb?: number };
  npu?: { type?: string; device?: string; tops?: number; cores?: number };
}

/** Produce the human label for a hardware category (CPU / GPU / NPU). */
export function hardwareLabel(kind: "cpu" | "gpu" | "npu", hw: HwShape | undefined | null): string {
  if (!hw) return "";
  if (kind === "cpu") {
    if (hw.cpu?.soc) return hw.cpu.soc.toUpperCase();
    const m = shortCpuName(hw.cpu?.model);
    if (m) return m;
    if (hw.cpu?.arch === "aarch64") return "ARM64";
    return "CPU";
  }
  if (kind === "gpu") {
    const gpu = hw.gpu;
    if (!gpu || !gpu.type || gpu.type === "none") return "";
    if (gpu.type === "nvidia") {
      const m = (gpu.model || "").replace(/NVIDIA\s*GeForce\s*/i, "").replace(/^NVIDIA\s*/i, "").trim() || "GPU";
      const vram = gpu.vram_mb ? ` ${Math.round(gpu.vram_mb / 1024)}GB` : "";
      return `NVIDIA ${m}${vram}`;
    }
    if (gpu.type === "amd") {
      const vram = gpu.vram_mb ? ` ${Math.round(gpu.vram_mb / 1024)}GB` : "";
      return `AMD ${gpu.model || "GPU"}${vram}`;
    }
    if (gpu.type === "apple") return gpu.model || "Apple Silicon";
    if (gpu.type === "mali") return gpu.model || "Mali GPU";
    return gpu.model || gpu.type.toUpperCase();
  }
  if (kind === "npu") {
    const npu = hw.npu;
    if (!npu || !npu.type || npu.type === "none") return "";
    if (npu.type === "rknpu") {
      const tops = npu.tops ? ` · ${npu.tops} TOPS` : "";
      return `RK3588${tops}`;
    }
    if (npu.device) return npu.device.toUpperCase();
    return npu.type.toUpperCase();
  }
  return "";
}

const trim = (n: number, digits: number) => String(Number(n.toFixed(digits)));

/** Processor, cores and memory of a machine, as far as they are known. */
export function machineLine(hw: HwShape & { ram_mb?: number }): string {
  const processor = hardwareLabel("cpu", hw);
  return join([
    processor !== "CPU" && processor,
    hw.cpu?.cores && `${hw.cpu.cores} cores`,
    hw.ram_mb && `${Math.round(hw.ram_mb / 1024)} GB memory`,
  ]);
}

/** Bytes a second on a drive. */
export function formatRate(bps: number): string {
  if (bps < 1024) return `${Math.round(bps)} B/s`;
  if (bps < 1024 ** 2) return `${trim(bps / 1024, 1)} KB/s`;
  if (bps < 1024 ** 3) return `${trim(bps / 1024 ** 2, 1)} MB/s`;
  return `${trim(bps / 1024 ** 3, 2)} GB/s`;
}

/** Bytes a second on the network, said in bits. */
export function formatNetRate(bytesPerSecond: number): string {
  const bits = Math.max(0, bytesPerSecond) * 8;
  if (bits < 1e5) return `${Math.round(bits / 1e3)} kbit/s`;
  if (bits < 1e9) return `${trim(bits / 1e6, 1)} Mbit/s`;
  return `${trim(bits / 1e9, 2)} Gbit/s`;
}

/** Unknown is a dash, never zero. */
export function formatMb(mb: number | null | undefined): string {
  if (mb === null || mb === undefined || Number.isNaN(mb) || mb < 0) return "\u2014";
  if (mb >= 1024) return `${trim(mb / 1024, 1)} GB`;
  return `${Math.round(mb)} MB`;
}

/** MB as "4.7" or "32" gigabytes. */
export const gigabytes = (mb: number) => trim(mb / 1024, 1);

export const percent = (v: number) => `${Math.round(v)} %`;

/** With a word when it matters, so it is not told by colour alone. */
export const temperature = (t: number) =>
  `${Math.round(t)}\u00a0\u00b0C${t > 70 ? " hot" : t > 55 ? " warm" : ""}`;

export const join = (parts: Array<string | false | 0 | null | undefined>) => parts.filter(Boolean).join(", ");
