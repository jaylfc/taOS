import type { ActivityData, DeviceStats } from "./types";

const gb = (bytes: number) => Math.round(bytes / 1024 ** 3);

/** The figures of another machine in the shape the meters take. What was not
 *  read stays null or is named in `unread`: never a zero. */
export function statsToActivity(stats: DeviceStats, hardware: ActivityData["hardware"]): ActivityData {
  const { cpu, memory, npu, gpus, thermal, disk, network } = stats;
  const drives = (disk ?? []).map((d) => ({ name: d.name, used_gb: gb(d.used), total_gb: gb(d.total) }));
  const used = (disk ?? []).reduce((sum, d) => sum + d.used, 0);
  const total = (disk ?? []).reduce((sum, d) => sum + d.total, 0);
  const cards = (gpus ?? []).map((g) => ({
    type: g.type ?? undefined,
    model: g.model ?? undefined,
    load: g.load === null && !g.freq_hz ? null : { load_percent: g.load, freq_hz: g.freq_hz ?? null, freq_max_hz: g.freq_max_hz },
    vram_percent: g.vram?.percent ?? null,
    vram_used_mb: g.vram?.used_mb ?? null,
    vram_total_mb: g.vram?.total_mb ?? null,
    shared_memory: g.shared_memory,
    temperature: g.temperature,
    watts: g.watts,
  }));
  const parts = { Memory: memory?.total_mb, "Graphics card": gpus, Network: network, Drives: disk, Temperatures: thermal };
  return {
    timestamp: 0,
    hardware,
    cpu: { cores: cpu?.cores ?? [], load_avg: cpu?.load_avg ?? undefined, overall_percent: cpu?.overall_percent ?? null },
    memory: {
      total_mb: memory?.total_mb ?? 0,
      used_mb: memory?.used_mb ?? 0,
      available_mb: memory?.available_mb ?? 0,
      percent: memory?.percent ?? null,
      swap_total_mb: memory?.swap_total_mb ?? 0,
      swap_used_mb: memory?.swap_used_mb ?? 0,
      swap_percent: memory?.swap_percent ?? 0,
    },
    npu: { cores: npu?.cores ?? null, freq_hz: npu?.freq_hz ?? null, type: npu?.type ?? undefined, tops: npu?.tops ?? undefined },
    gpu: { load: null, vram_percent: null, vram_used_mb: null, vram_total_mb: null },
    gpus: cards,
    thermal: (thermal ?? []).flatMap((z) => (z.temp_c === null ? [] : [{ name: z.name, temp_c: z.temp_c }])),
    zram: [],
    disk: { usage_percent: total > 0 ? (used / total) * 100 : 0, total_gb: gb(total), used_gb: gb(used), drives },
    network: network ?? [],
    unread: Object.entries(parts).filter(([, value]) => value === null || value === undefined).map(([title]) => title),
    processes: [],
  };
}
