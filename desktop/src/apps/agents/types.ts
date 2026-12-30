import { type AgentModel } from "@/components/ModelPickerFlow";

/* ------------------------------------------------------------------ */
/*  Shared types                                                        */
/* ------------------------------------------------------------------ */

export interface AgentPermissions {
  filesystem?: "read" | "write" | "none";
  network?: "allow" | "deny" | "allowlist";
  network_allowlist?: string[];
  clipboard?: "yes" | "no";
  camera?: "yes" | "no";
  audio?: "yes" | "no";
}

export interface Agent {
  name: string;
  display_name?: string;
  host: string;
  /** The machine it runs on (see lib/machines). */
  device_id?: string | null;
  device_name?: string | null;
  is_controller?: boolean | null;
  color: string;
  emoji?: string;
  status: "running" | "stopped" | "error" | "deploying";
  /** Absent when the server has no count. */
  vectors?: number;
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
  /** Declared permissions (taOS #133): recorded, not enforced. */
  permissions?: AgentPermissions;
}

export interface GuestAgent {
  name: string;
  canonical_id?: string;
  handle?: string;
  guest: true;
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
  archived_by?: string;
  snapshot_name?: string | null;
  kept_container?: boolean;
  autostart_before?: string | null;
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
