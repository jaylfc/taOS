import type { MachineRow } from "./machines";
import type { ModelHostKind } from "./models";

// #760: resolve the host of a model id for badging. The aggregated catalog
// keeps one entry per (host, model), so a bare id can live on several
// hosts at once, while saved settings store only the id. A host may be
// named only when every entry for the id agrees on a single one —
// otherwise the honest rendering is no badge rather than a badge naming
// a machine that may not be the one serving the model.

export interface ModelHostRef {
  host: string;
  hostKind: ModelHostKind;
  hostRow?: MachineRow;
}

export function uniqueModelHost(
  models: readonly { id: string; host?: string; hostKind?: ModelHostKind; hostRow?: MachineRow }[],
  id: string,
): ModelHostRef | null {
  let found: ModelHostRef | null = null;
  for (const m of models) {
    if (m.id !== id) continue;
    const host = m.host ?? "";
    const hostKind = m.hostKind ?? "controller";
    if (found && (found.host !== host || found.hostKind !== hostKind)) {
      return null;
    }
    found = { host, hostKind, ...(m.hostRow ? { hostRow: m.hostRow } : {}) };
  }
  return found;
}
