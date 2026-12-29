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

export function formatBytes(bps: number): string {
  if (bps < 1024) return `${bps} B/s`;
  if (bps < 1024 * 1024) return `${(bps / 1024).toFixed(1)} KB/s`;
  if (bps < 1024 * 1024 * 1024) return `${(bps / (1024 * 1024)).toFixed(1)} MB/s`;
  return `${(bps / (1024 * 1024 * 1024)).toFixed(2)} GB/s`;
}

export function formatMb(mb: number | null | undefined): string {
  if (mb === null || mb === undefined) return "\u2014";
  if (mb >= 1024) return `${(mb / 1024).toFixed(1)} GB`;
  return `${mb} MB`;
}

export function colourForLoad(pct: number): string {
  // Token-backed traffic-light scale so the bar tracks the theme.
  if (pct < 50) return "var(--color-traffic-maximize)";
  if (pct < 80) return "var(--color-traffic-minimize)";
  return "var(--color-traffic-close)";
}
