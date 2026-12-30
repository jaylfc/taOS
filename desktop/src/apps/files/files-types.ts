/* ------------------------------------------------------------------ */
/*  Types                                                              */
/* ------------------------------------------------------------------ */

export interface FileEntry {
  name: string;
  path: string;
  is_dir: boolean;
  size: number;
  modified: number;
}

export interface SharedFolder {
  id: number;
  name: string;
  description: string;
  agents: { name: string; permission: string }[];
  created_at?: string;
}

export interface AgentSummary {
  name: string;
  display_name?: string;
  emoji?: string;
  framework?: string;
}

// Entry returned by GET /api/files/locations: a built-in location that exists
// on this device. The server decides the set, the sidebar renders it.
export interface BuiltInLocation {
  id: string;
  label: string;
}

export interface WorkspaceStats {
  total_files: number;
  total_size: number;
}

/* ------------------------------------------------------------------ */
/*  Helpers                                                            */
/* ------------------------------------------------------------------ */

