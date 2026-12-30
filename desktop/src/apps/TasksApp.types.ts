export interface LastResult { started_at: number; duration_ms: number; ok: boolean | null; reason: string }

export interface Task {
  id: number;
  name: string;
  agent_name: string | null;
  schedule: string;
  /** IANA name; empty means UTC. */
  timezone: string;
  command: string;
  description: string;
  enabled: boolean;
  last_run: string | number | null;
  cannot_run?: boolean;
  last_result?: LastResult | null;
}

export interface Preset {
  id?: number;
  name: string;
  schedule?: string;
  command?: string;
  description: string;
  tasks?: { name: string; schedule: string; command: string; description?: string }[];
}
