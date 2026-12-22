import { type AgentModel } from "@/components/ModelPickerFlow";

/* ------------------------------------------------------------------ */
/*  Shared types                                                        */
/* ------------------------------------------------------------------ */

export interface Agent {
  name: string;
  display_name?: string;
  host: string;
  color: string;
  emoji?: string;
  status: "running" | "stopped" | "error" | "deploying";
  vectors: number;
  framework?: string;
  /** Current chat model, shown as an indicator line on the card when known. */
  model?: string;
  paused?: boolean;
  /** Live container state is Frozen (incus pause). Set from
   *  GET /api/agents/containers; the agent reads as paused. */
  frozen?: boolean;
  on_worker_failure?: "pause" | "fallback" | "escalate-immediately";
  fallback_models?: string[];
  kv_cache_quant_k?: string;
  kv_cache_quant_v?: string;
  kv_cache_quant_boundary_layers?: number;
  soul_md?: string;
  agent_md?: string;
  source_persona_id?: string | null;
  migrated_to_v2_personas?: boolean;
  framework_version_sha?: string | null;
  memory_mode?: "both" | "framework" | "taosmd";
  /** Machine the agent record names (its record's remote, or "local"). */
  machine?: string;
  /** Incus container backing the agent. */
  container?: string | null;
  /** Storage pool the container lives on. */
  storage_pool?: string | null;
  /** Memory limit in MiB. */
  memory_limit_mb?: number | null;
  /** Current memory use in MiB. */
  memory_usage_mb?: number | null;
  /** CPU limit in cores. */
  cpu_limit_cores?: number | null;
  /** Current CPU use. */
  cpu_usage?: number | null;
  /** Registry/system id for the agent. */
  system_id?: string | null;
}

export interface DiskState {
  used_gib: number;
  quota_gib: number;
  percent: number;
  state: "ok" | "warn" | "hard";
  last_checked_at: string;
}

export interface ArchivedAgent {
  id: string;
  archived_at: string;             // "YYYYMMDDTHHMMSS"
  archived_slug: string;
  archive_container: string;
  archive_dir: string;
  original: {
    name?: string;
    display_name?: string;
    color?: string;
    emoji?: string;
    model?: string;
    framework?: string;
  };
}

export interface Framework {
  id: string;
  name: string;
  description: string;
  verification_status: "tested" | "beta" | "experimental" | "broken";
  tracking_issue?: string;
}

// AgentModel is defined and exported from ModelPickerFlow
export type Model = AgentModel;
