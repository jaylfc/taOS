import { normalizeBackendName, type ClusterWorker } from "@/lib/cluster";
import type { LoadedModel } from "./types";

/** The controller's loaded models plus what each worker's heartbeat says is in
 *  memory right now (`loaded_models`, never the catalogue of pulled models). */
export function mergeLoaded(local: LoadedModel[], workers: ClusterWorker[]): LoadedModel[] {
  const out: LoadedModel[] = local.map((m) => ({ ...m, host: m.host ?? "controller" }));
  const num = (v: unknown) => (typeof v === "number" ? v : null);
  for (const w of workers) {
    for (const b of w.backends ?? []) {
      const backend = normalizeBackendName(b.name ?? b.type ?? "backend");
      const active = (b as { loaded_models?: unknown }).loaded_models;
      for (const model of Array.isArray(active) ? active : []) {
        if (typeof model === "string") {
          out.push({ name: model, backend, purpose: "", host: w.name });
        } else if (model && typeof model === "object") {
          const m = model as Record<string, unknown>;
          out.push({
            name: String(m["name"] ?? m["id"] ?? "model"),
            backend,
            purpose: String(m["purpose"] ?? m["capability"] ?? ""),
            size_mb: num(m["size_mb"]),
            vram_mb: num(m["vram_mb"]),
            ram_mb: num(m["ram_mb"]),
            host: w.name,
          });
        }
      }
    }
  }
  return out;
}
