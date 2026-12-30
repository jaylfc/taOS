/** Something a kind of channel asks for. A "secret" field holds the NAME of an entry in Secrets, never the token. */
export interface Field {
  name: string;
  label: string;
  type: "text" | "number" | "url" | "secret";
  required: boolean;
  start: string;
}

export interface Kind {
  id: string;
  name: string;
  description: string;
  advanced: boolean;
  fields: Field[];
}

export interface Channel {
  id: number;
  agent: string;
  kind: string;
  enabled: boolean;
  config: Record<string, unknown>;
}

export interface Agent {
  name: string;
  title: string;
}

export interface Everything {
  channels: Channel[];
  kinds: Kind[];
  agents: Agent[];
  /** What the controller runs, or null when it did not say. */
  running: { platform: string; agent: string }[] | null;
  /** Names in Secrets; null for a person who may not see them. */
  secrets: string[] | null;
}
