import type { MachineRow } from "@/lib/machines";

export type ModelsPageId = "computers" | "cloud" | "offline";

export interface DownloadedModel {
  id: string;
  filename: string;
  size: string;
  format: string;
  quantization?: string;
  host: string;
  hostKind: "controller" | "worker" | "cloud";
  /** The computer's own row: its identity fields say which machine it is. */
  hostRow?: MachineRow;
  backend?: string;
  modelId?: string;
}

export interface AvailableModel {
  id: string;
  name: string;
  description: string;
  compatibility: "green" | "yellow" | "red";
  capabilities: string[];
  size: string;
  variantId?: string;
  installed?: boolean;
}

export interface DownloadState {
  downloadId?: string;
  /** The catalogue model this download belongs to; one model can have several. */
  appId?: string;
  /** Keeps a row started here the same element once its download id is known. */
  rowKey?: string;
  name?: string;
  percent: number;
  status: "starting" | "downloading" | "complete" | "error";
  error?: string;
}

export interface ProviderModel {
  id?: string;
  name?: string;
  [key: string]: unknown;
}

export type ProviderCategory = "local" | "network" | "cloud";

export interface Provider {
  name: string;
  type: string;
  url: string;
  priority?: number;
  api_key_secret?: string;
  has_inline_key?: boolean;
  model?: string;
  status: string;
  response_ms: number;
  models: ProviderModel[];
  source?: string;
  category?: ProviderCategory;
  worker_name?: string;
  worker_url?: string;
  worker_platform?: string;
  lifecycle_state?: "stopped" | "starting" | "running" | "draining" | "stopping" | "error";
  auto_manage?: boolean;
  keep_alive_minutes?: number;
  enabled?: boolean;
}

export interface AgentSummary {
  name: string;
  display_name?: string;
  model?: string;
  permitted_models?: string[];
}

export type TestResult = {
  reachable: boolean;
  response_ms?: number;
  models?: ProviderModel[];
  error?: string;
} | null;

export const FALLBACK_CLOUD_TYPES = [
  "openai",
  "anthropic",
  "openrouter",
  "kilocode",
  "deepseek",
  "nous",
  "openai-compatible",
] as const;

export const FALLBACK_LOCAL_TYPES = [
  "rkllama",
  "ollama",
  "llama-cpp",
  "vllm",
  "exo",
  "mlx",
  "sd-cpp",
] as const;

export const DEFAULT_PROVIDER_URLS: Record<string, string> = {
  openai: "https://api.openai.com/v1",
  anthropic: "https://api.anthropic.com/v1",
  openrouter: "https://openrouter.ai/api/v1",
  kilocode: "https://api.kilo.ai/api/gateway",
  deepseek: "https://api.deepseek.com",
  nous: "https://inference-api.nousresearch.com/v1",
  ollama: "http://localhost:11434",
  rkllama: "http://localhost:7833",
  "llama-cpp": "http://localhost:8080",
  vllm: "http://localhost:8000",
};
