export type Page = "overview" | "sessions" | "how" | "agents" | "settings";

/** A session as the catalog sends it. */
export interface Session {
  id: number;
  date?: string;
  topic?: string;
  description?: string;
  category?: string;
  start_str?: string;
  end_str?: string;
  duration_str?: string;
}

export interface SessionLines extends Session {
  archive_lines?: unknown[];
}

export interface Stats {
  kg?: { entities?: number; triples?: number };
  archive?: { total_events?: number; disk_usage_mb?: number; newest_event?: number };
  vector?: object;
  crystals?: object;
}

export interface CatalogStats {
  total_sessions?: number;
  days_cataloged?: number;
  last_split_date?: string | null;
}

export interface Agent {
  name: string;
  display_name?: string;
  color?: string;
  memory_mode?: string;
}

export interface Endpoint {
  url?: string;
  is_local?: boolean;
  reachable?: boolean;
  tier?: string;
}

export interface Capabilities {
  name?: string;
  version?: string;
  capabilities?: string[];
}

export interface MemoryModel {
  model: string | null;
  supported: boolean;
}

export interface SchemaProperty {
  type?: string;
  title?: string;
  description?: string;
  enum?: string[];
  minimum?: number;
  maximum?: number;
  default?: unknown;
}

export interface Schema {
  properties?: Record<string, SchemaProperty>;
}

export type Values = Record<string, unknown>;
