export interface ActivityData {
  timestamp: number;
  hardware: {
    board?: string;
    cpu?: { model?: string; arch?: string; cores?: number; soc?: string };
    gpu?: { type?: string; model?: string; vram_mb?: number };
    gpus?: Array<{ type?: string; model?: string; vram_mb?: number }>;
    npu?: { type?: string; tops?: number; cores?: number };
    ram_mb?: number;
  };
  cpu: {
    cores: Array<{ core: number; load_percent: number; freq_khz?: number; governor?: string }>;
    load_avg?: number[];
    overall_percent: number;
  };
  memory: {
    total_mb: number;
    used_mb: number;
    available_mb: number;
    percent: number;
    swap_total_mb: number;
    swap_used_mb: number;
    swap_percent: number;
  };
  npu: {
    cores: Array<{ core: number; load_percent: number }> | null;
    freq_hz: number | null;
    type?: string;
    tops?: number;
  };
  gpu: {
    load: { load_percent: number | null; freq_hz: number | null } | null;
    vram_percent: number | null;
    vram_used_mb: number | null;
    vram_total_mb: number | null;
    type?: string;
  };
  gpus: Array<{
    type?: string;
    model?: string;
    load: { load_percent: number | null; freq_hz: number | null; freq_max_hz?: number | null } | null;
    vram_percent: number | null;
    vram_used_mb: number | null;
    vram_total_mb: number | null;
    shared_memory?: boolean;
  }>;
  thermal: Array<{ name: string; temp_c: number }>;
  zram: Array<{ device: string; orig_mb: number; compr_mb: number; ratio: number }>;
  disk: {
    io_rate: { read_bps: number; write_bps: number };
    usage_percent: number;
    total_gb: number;
    used_gb: number;
  };
  network: Array<{ name: string; rx_bps: number; tx_bps: number; rx_total: number; tx_total: number }>;
  processes: Array<{ pid: number; name: string; user: string; rss_mb: number; cpu_percent: number }>;
}

export interface LoadedModel {
  name: string;
  backend: string;
  purpose: string;
  size_mb?: number | null;
  vram_mb?: number | null;
  ram_mb?: number | null;
  /** Worker that hosts this model. "controller" for the local TAOS host,
   *  worker name for cluster-attached workers. */
  host?: string;
  /** Finds its events: see feedKey in loaded-models.ts. */
  feedKey?: string;
}

export interface SchedulerResource {
  name: string;
  platform: string;
  runtime: string;
  runtime_version: string;
  concurrency: number;
  in_flight: number;
  tier: number;
  capabilities: string[];
  potential_capabilities: string[];
}

export interface SchedulerStats {
  submitted: number;
  completed: number;
  errors: number;
  rejected: number;
  active: number;
  resources: SchedulerResource[];
}

export interface SchedulerTask {
  task_id: string;
  capability: string;
  submitter: string;
  resource: string | null;
  status: string;
  elapsed_seconds: number | null;
  started_at: number | null;
  completed_at: number | null;
}

export type FailureKind = "refused" | "offline" | "other";
export interface Failure { kind: FailureKind; message: string }
/** Past readings, oldest first, by part: the charts' only source. */
export type History = Record<string, number[]>;
export type Page = "now" | "models" | "jobs" | "devices" | "programs";
