import { normalizeBackendName, type ClusterWorker } from "@/lib/cluster";
import { isControllerRow, type MachineRow } from "@/lib/machines";
import type { LoadedModel } from "./types";

/** The model feed calls the controller this, its row in the cluster "local". */
const CONTROLLER = "controller";

/** What the model feed calls the machine of a cluster row. */
export const feedWorker = (w: ClusterWorker) => (isControllerRow(w as MachineRow) ? CONTROLLER : w.name);

/** One model on one backend, as the events name it. */
export const feedKey = (worker: string, backend: string, model: string) => JSON.stringify([worker, backend, model]);

/** The controller's loaded models plus what each worker's heartbeat says is in
 *  memory right now (`loaded_models`, never the catalogue of pulled models). */
export function mergeLoaded(local: LoadedModel[], workers: ClusterWorker[]): LoadedModel[] {
  const out: LoadedModel[] = local.map((m) => ({
    ...m, host: m.host ?? CONTROLLER, feedKey: feedKey(CONTROLLER, m.backend, m.name),
  }));
  const num = (v: unknown) => (typeof v === "number" ? v : null);
  for (const w of workers) {
    for (const b of w.backends ?? []) {
      const raw = b.name ?? b.type ?? "backend";
      const backend = normalizeBackendName(raw);
      const key = (name: string) => feedKey(feedWorker(w), raw, name);
      const active = (b as { loaded_models?: unknown }).loaded_models;
      for (const model of Array.isArray(active) ? active : []) {
        if (typeof model === "string") {
          out.push({ name: model, backend, purpose: "", host: w.name, feedKey: key(model) });
        } else if (model && typeof model === "object") {
          const m = model as Record<string, unknown>;
          const name = String(m["name"] ?? m["id"] ?? "model");
          out.push({
            name,
            backend,
            purpose: String(m["purpose"] ?? m["capability"] ?? ""),
            size_mb: num(m["size_mb"]),
            vram_mb: num(m["vram_mb"]),
            ram_mb: num(m["ram_mb"]),
            host: w.name,
            feedKey: key(name),
          });
        }
      }
    }
  }
  return out;
}
