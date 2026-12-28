/**
 * Shared cluster-wide model aggregation.
 *
 * The Models app and the Deploy Agent wizard both want to show a UNION of
 * models available anywhere in the TAOS cluster:
 *   1. Controller-local downloaded models (from /api/models downloaded_files)
 *   2. Worker-hosted models reported via /api/cluster/workers
 *      (each worker.backends[].models[])
 *   3. Cloud provider models (from /api/providers)
 *
 * Each entry carries a `host` field (controller name, worker name, or
 * provider display name) so the UI can badge it with the shared HostBadge
 * component (src/components/HostBadge.tsx).
 */
import type { MachineRow } from "@/lib/machines";
import type { ClusterWorker } from "@/lib/cluster";

export type ModelHostKind = "controller" | "worker" | "cloud";

export interface AggregatedModel {
  /** Stable identifier unique per (host, id). */
  key: string;
  /** Model identifier (filename for local, model id for workers/cloud). */
  id: string;
  /** Display name. */
  name: string;
  /** Where the model lives. */
  host: string;
  hostKind: ModelHostKind;
  /** The worker it runs on: its identity fields say which machine that is. */
  hostRow?: MachineRow;
  /** Optional backend/runtime label (e.g. "llama.cpp", "ollama"). */
  backend?: string;
  /** Optional size label, if known. */
  size?: string;
  /** Optional format (GGUF, etc.). */
  format?: string;
  quantization?: string;
  /** Catalog manifest id — set for controller-local files the backend could
   *  match against a manifest variant's naming convention. Lets Delete call
   *  DELETE /api/models/{modelId} instead of guessing it from the filename. */
  modelId?: string;
}

const SIZE_RE = /[Qq]\d[_A-Za-z0-9]*/;

function fmtSize(mb: number): string {
  if (!mb || mb <= 0) return "";
  return mb >= 1024 ? `${(mb / 1024).toFixed(1)} GB` : `${mb} MB`;
}

export interface ControllerDownloaded {
  filename: string;
  size_mb?: number;
  format?: string;
  model_id?: string;
}

/** Map a controller /api/models downloaded_files entry to an AggregatedModel. */
export function controllerDownloadedToAggregated(
  d: ControllerDownloaded,
  host = "controller",
): AggregatedModel {
  const filename = d.filename ?? "unknown";
  const quant = filename.match(SIZE_RE)?.[0]?.toUpperCase();
  return {
    key: `controller:${filename}`,
    id: filename,
    name: filename,
    host,
    hostKind: "controller",
    size: fmtSize(d.size_mb ?? 0),
    format: (d.format ?? "bin").toUpperCase(),
    quantization: quant,
    modelId: d.model_id,
  };
}

/** Resolve a display name for a worker — prefer the registered name unless it's
 *  generic ("localhost", "127.0.0.1"), in which case fall back to the URL hostname. */
function workerDisplayName(w: ClusterWorker): string {
  const name = (w.name ?? "").trim();
  const generic = !name || name === "localhost" || name === "127.0.0.1";
  if (!generic) return name;
  try { return new URL(w.url).hostname || name || "worker"; } catch { return name || "worker"; }
}

/** Flatten worker.backends[].models[] into AggregatedModel entries.
 *  Falls back to top-level w.models[] for older workers that don't report backends. */
export function workersToAggregated(workers: ClusterWorker[]): AggregatedModel[] {
  const out: AggregatedModel[] = [];
  for (const w of workers) {
    const wname = workerDisplayName(w);

    // Prefer nested backends[].models[] — more info (backend name/type)
    const backends = w.backends ?? [];
    if (backends.length > 0) {
      for (const b of backends) {
        const backendName = b.name ?? b.type ?? "backend";
        for (const model of b.models ?? []) {
          if (typeof model === "string") {
            out.push({ key: `worker:${wname}:${backendName}:${model}`, id: model, name: model, host: wname, hostKind: "worker", hostRow: w, backend: backendName });
          } else if (model && typeof model === "object") {
            const id = (model.id ?? model.name ?? "unknown") as string;
            const nm = (model.name ?? model.id ?? "unknown") as string;
            const sz = typeof model.size_mb === "number" ? fmtSize(model.size_mb) : undefined;
            out.push({ key: `worker:${wname}:${backendName}:${id}`, id, name: nm, host: wname, hostKind: "worker", hostRow: w, backend: backendName, size: sz });
          }
        }
      }
    } else if (Array.isArray(w.models) && w.models.length > 0) {
      // Fallback: flat model list with no backend detail
      for (const model of w.models) {
        out.push({ key: `worker:${wname}:${model}`, id: model, name: model, host: wname, hostKind: "worker", hostRow: w });
      }
    }
  }
  return out;
}

export interface CloudProvider {
  name?: string;
  type?: string;
  model?: string;
  models?: { id?: string; name?: string }[];
  // Optional — set by /api/providers when the entry is sourced from a
  // remote worker's heartbeat (e.g. ``worker:fedora-worker``). Used by
  // the picker to keep network-attached and locally-configured local
  // providers in different lanes.
  source?: string;
}

export const CLOUD_PROVIDER_TYPES = ["openai", "anthropic", "openrouter", "kilocode", "deepseek", "nous", "openai-compatible"] as const;

/** Flatten /api/providers cloud providers into AggregatedModel entries. */
export function cloudProvidersToAggregated(providers: CloudProvider[]): AggregatedModel[] {
  const out: AggregatedModel[] = [];
  for (const p of providers ?? []) {
    if (!p || !p.type || !(CLOUD_PROVIDER_TYPES as readonly string[]).includes(p.type)) continue;
    const providerName = p.name ?? p.type;
    const list = Array.isArray(p.models) ? p.models : [];
    if (list.length === 0) {
      const id = p.model ?? "default";
      out.push({
        key: `cloud:${providerName}:${id}`,
        id,
        name: `${providerName} default`,
        host: providerName,
        hostKind: "cloud",
        backend: p.type,
      });
      continue;
    }
    for (const m of list) {
      const id = m.id ?? m.name ?? "unknown";
      out.push({
        key: `cloud:${providerName}:${id}`,
        id,
        name: m.name ?? id,
        host: providerName,
        hostKind: "cloud",
        backend: p.type,
      });
    }
  }
  return out;
}

/** Flatten /api/providers entries that are NEITHER cloud nor worker-attached
 *  — i.e. backends configured directly on the controller (a local ollama
 *  on localhost, a manually-added llama-cpp endpoint, etc.). They show
 *  alongside catalog-installed local models in the picker's controller
 *  lane. johny-mnemonic surfaced this gap on #356.
 *
 *  Reuses the cloud filter rules in negative: skip anything in
 *  CLOUD_PROVIDER_TYPES (handled by cloudProvidersToAggregated) and
 *  anything whose source is ``worker:*`` (handled by workers). What's
 *  left is "local controller-hosted".
 */
export function localProvidersToAggregated(providers: CloudProvider[]): AggregatedModel[] {
  const out: AggregatedModel[] = [];
  for (const p of providers ?? []) {
    if (!p || !p.type) continue;
    if ((CLOUD_PROVIDER_TYPES as readonly string[]).includes(p.type)) continue;
    if (typeof p.source === "string" && p.source.startsWith("worker:")) continue;
    const providerName = p.name ?? p.type;
    const list = Array.isArray(p.models) ? p.models : [];
    if (list.length === 0) {
      const id = p.model ?? "default";
      out.push({
        key: `local:${providerName}:${id}`,
        id,
        name: `${providerName} default`,
        host: providerName,
        hostKind: "controller",
        backend: p.type,
      });
      continue;
    }
    for (const m of list) {
      const id = m.id ?? m.name ?? "unknown";
      out.push({
        key: `local:${providerName}:${id}`,
        id,
        name: m.name ?? id,
        host: providerName,
        hostKind: "controller",
        backend: p.type,
      });
    }
  }
  return out;
}

/** Fetch /api/cluster/workers, reporting failure separately from an
 *  honestly empty worker list: the two look identical in the workers
 *  array, but a caller that latches "loaded" needs to know a source
 *  failed so it can retry instead of stranding that source's models. */
export async function fetchClusterWorkersDetailed(): Promise<{ workers: ClusterWorker[]; failed: boolean }> {
  try {
    const res = await fetch("/api/cluster/workers", {
      headers: { Accept: "application/json" },
    });
    if (!res.ok) return { workers: [], failed: true };
    const ct = res.headers.get("content-type") ?? "";
    if (!ct.includes("application/json")) return { workers: [], failed: true };
    const data = await res.json();
    if (Array.isArray(data)) return { workers: data as ClusterWorker[], failed: false };
    if (Array.isArray(data?.workers)) return { workers: data.workers as ClusterWorker[], failed: false };
    return { workers: [], failed: true };
  } catch {
    return { workers: [], failed: true };
  }
}

/**
 * Fetch /api/cluster/workers and return the workers list.
 * Returns [] on any failure so callers can cheerfully union it in.
 */
export async function fetchClusterWorkers(): Promise<ClusterWorker[]> {
  return (await fetchClusterWorkersDetailed()).workers;
}

/** Fetch /api/providers, reporting failure separately from an honestly
 *  empty list, for the same reason as fetchClusterWorkersDetailed. */
async function fetchCloudProvidersDetailed(): Promise<{ providers: CloudProvider[]; failed: boolean }> {
  try {
    const res = await fetch("/api/providers", {
      headers: { Accept: "application/json" },
    });
    if (!res.ok) return { providers: [], failed: true };
    const ct = res.headers.get("content-type") ?? "";
    if (!ct.includes("application/json")) return { providers: [], failed: true };
    const data = await res.json();
    if (Array.isArray(data)) return { providers: data as CloudProvider[], failed: false };
    return { providers: [], failed: true };
  } catch {
    return { providers: [], failed: true };
  }
}

/** Fetch /api/providers and return the raw array. Returns [] on any failure. */
export async function fetchCloudProviders(): Promise<CloudProvider[]> {
  return (await fetchCloudProvidersDetailed()).providers;
}

/**
 * Build the unified agent model list exactly the way the agent deploy
 * wizard does, so every model chooser (deploy wizard, taOS agent settings)
 * shows the same set: downloaded controller-catalog models, cluster-worker
 * models, and cloud-provider models from LiteLLM's /v1/models keyed back to
 * their provider via /api/providers.
 *
 * The cloud lane intersects LiteLLM's authoritative /v1/models with the
 * provider map so each entry lands under the right source (cloud / worker /
 * controller) and aliases LiteLLM exposes for routing are dropped.
 */
export interface LoadAgentModelsResult {
  models: AggregatedModel[];
  /** Sources that failed during this load ("controller" | "workers" |
   *  "cloud"). Empty when every source answered. A failed source's models
   *  are simply absent from `models`, so a caller must not treat the load
   *  as complete when this is non-empty. */
  failedSources: string[];
}

export async function loadAgentModelsWithStatus(): Promise<LoadAgentModelsResult> {
  const out: AggregatedModel[] = [];
  const failedSources: string[] = [];

  // 1) Downloaded controller-catalog models.
  try {
    const res = await fetch("/api/models", { headers: { Accept: "application/json" } });
    const ct = res.headers.get("content-type") ?? "";
    if (!res.ok || !ct.includes("application/json")) failedSources.push("controller");
    if (res.ok && ct.includes("application/json")) {
      const data = await res.json();
      const list: Record<string, unknown>[] = Array.isArray(data)
        ? data
        : Array.isArray(data?.models) ? data.models : [];
      for (const m of list.filter((m) => m.has_downloaded_variant === true)) {
        out.push({
          key: `controller:${String(m.id)}`,
          id: String(m.id),
          name: String(m.name ?? m.id),
          host: "controller",
          hostKind: "controller",
        });
      }
    }
  } catch { failedSources.push("controller"); /* leave controller models empty */ }

  // 2) Cluster-worker-hosted models.
  try {
    const { workers, failed } = await fetchClusterWorkersDetailed();
    if (failed) failedSources.push("workers");
    out.push(...workersToAggregated(workers));
  } catch { failedSources.push("workers"); /* leave worker models empty */ }

  // 3) Cloud-provider models: LiteLLM /v1/models keyed back to a provider.
  try {
    const [modelsRes, { providers, failed: providersFailed }] = await Promise.all([
      fetch("/api/providers/models?refresh=true", { headers: { Accept: "application/json" } }),
      fetchCloudProvidersDetailed(),
    ]);
    const providerByModelId = new Map<string, { name: string; kind: ModelHostKind }>();
    for (const p of providers) {
      const isCloud = (CLOUD_PROVIDER_TYPES as readonly string[]).includes(p.type ?? "");
      const isNetwork = typeof p.source === "string" && p.source.startsWith("worker:");
      const kind: ModelHostKind = isCloud ? "cloud" : isNetwork ? "worker" : "controller";
      const pname = p.name ?? p.type ?? "provider";
      for (const m of Array.isArray(p.models) ? p.models : []) {
        const mid = m.id ?? m.name;
        if (mid && !providerByModelId.has(mid)) providerByModelId.set(mid, { name: pname, kind });
      }
    }
    const mct = modelsRes.headers.get("content-type") ?? "";
    const modelsOk = modelsRes.ok && mct.includes("application/json");
    if (modelsOk) {
      const body = await modelsRes.json();
      const data: { id?: string }[] = Array.isArray(body?.data) ? body.data : [];
      for (const entry of data) {
        const mid = entry?.id;
        if (!mid || typeof mid !== "string") continue;
        if (mid === "default" || mid === "taos-embedding-default") continue;
        const provider = providerByModelId.get(mid);
        if (!provider) continue; // LiteLLM internal alias, not a real provider model
        out.push({
          key: `${provider.kind}:${provider.name}:${mid}`,
          id: mid,
          name: `${mid} (${provider.name})`,
          host: provider.name,
          hostKind: provider.kind,
        });
      }
    }
    // Without the provider map every cloud model above was dropped, so a
    // failed /api/providers counts as much as a failed model list.
    if (providersFailed || !modelsOk) failedSources.push("cloud");
  } catch { failedSources.push("cloud"); /* leave cloud models empty */ }

  // Dedupe on (hostKind, host, id); first writer wins (controller over worker).
  const seen = new Set<string>();
  const union: AggregatedModel[] = [];
  for (const m of out) {
    const k = `${m.hostKind}:${m.host}:${m.id}`;
    if (seen.has(k)) continue;
    seen.add(k);
    union.push(m);
  }
  return { models: union, failedSources };
}

/** The unified model list only, for callers that do not need the
 *  per-source failure report. Same data as loadAgentModelsWithStatus. */
export async function loadAgentModels(): Promise<AggregatedModel[]> {
  return (await loadAgentModelsWithStatus()).models;
}

