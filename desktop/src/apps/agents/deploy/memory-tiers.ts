// Tier metadata kept in sync with backend MEMORY_TIERS constant.
export const MEMORY_TIER_INFO: Record<string, { label: string; description: string; min_ram_mb: number; needs_accel: boolean }> = {
  lite:     { label: "Lite",     description: "Works on any device. nomic-embed-text-v1.5 (~270MB). Slower retrieval.", min_ram_mb: 1024,  needs_accel: false },
  standard: { label: "Standard", description: "Recommended for most users. bge-m3 (~2.3GB). Balanced.",                min_ram_mb: 4096,  needs_accel: false },
  heavy:    { label: "Heavy",    description: "Best quality. bge-m3 + qwen3-reranker-0.6b (~3.5GB). Needs GPU/NPU.",   min_ram_mb: 8192,  needs_accel: true  },
};

/** Whitelist of known verification_status values (mirrors Framework type union). */
export const VALID_STATUSES = new Set(["tested", "beta", "experimental", "broken"]);

/** Parse a tier_id like "arm-vulkan-8gb" and return RAM in MB. */
function tierIdRamMb(tierId: string): number {
  const m = tierId.match(/(\d+)gb/i);
  return m && m[1] ? parseInt(m[1], 10) * 1024 : 0;
}

/** Return the largest MEMORY_TIERS key the device tier_id can support. */
export function bestMemoryTierForDevice(deviceTierId: string): string {
  const ram = tierIdRamMb(deviceTierId);
  const hasAccel = /vulkan|cuda|npu|gpu/i.test(deviceTierId);
  if (ram >= 8192 && hasAccel) return "heavy";
  if (ram >= 4096) return "standard";
  return "lite";
}
