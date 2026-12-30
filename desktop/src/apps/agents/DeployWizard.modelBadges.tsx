import { X } from "lucide-react";
import { HostBadge } from "@/components/HostBadge";
import { uniqueModelHost } from "@/lib/model-host";
import { type Model } from "./types";

// #760: the deploy wizard badges a model's host wherever the model is
// named — the selected-model card, the fallback list and the review
// step. The badge itself is the shared HostBadge; these small components
// own the "one host only, otherwise no badge" lookup for each spot.

export function ModelHostBadge({ models, modelId, modelsComplete = true }: { models: readonly Model[]; modelId: string; modelsComplete?: boolean }) {
  // No badge until every source answered: a missing source can hide a
  // second host for the same id, so a "unique" host may not be unique.
  const h = modelsComplete ? uniqueModelHost(models, modelId) : null;
  return h ? <HostBadge host={h.host} hostKind={h.hostKind} row={h.hostRow} /> : null;
}

/** One row of the fallback-models list in the failure-policy step. */
export function FallbackModelRow({ models, modelId, index, onRemove, modelsComplete }: {
  models: readonly Model[];
  modelsComplete?: boolean;
  modelId: string;
  index: number;
  onRemove: () => void;
}) {
  return (
    <div className="flex items-center gap-2 px-3 py-2 rounded-lg border border-shell-border bg-shell-bg-deep">
      <span className="flex-1 text-sm truncate">
        {models.find((mo) => mo.id === modelId)?.name ?? modelId}
      </span>
      <ModelHostBadge models={models} modelId={modelId} modelsComplete={modelsComplete} />
      <button
        onClick={onRemove}
        className="text-shell-text-tertiary hover:text-[var(--color-shell-hue-red)] transition-colors"
        aria-label={`Remove fallback model ${index + 1}`}
      >
        <X size={14} />
      </button>
    </div>
  );
}

/** The review step's Fallbacks line: every fallback's name, badged. */
export function ReviewFallbacksValue({ models, fallbackModels, modelsComplete }: {
  models: readonly Model[];
  fallbackModels: readonly string[];
  modelsComplete?: boolean;
}) {
  return (
    <span className="inline-flex flex-wrap items-center justify-end gap-x-2 gap-y-1">
      {fallbackModels.filter(Boolean).map((fid, i) => (
        <span key={fid} className="inline-flex items-center gap-1.5">
          {i > 0 ? <span aria-hidden="true">,</span> : null}
          {models.find((mo) => mo.id === fid)?.name ?? fid}
          <ModelHostBadge models={models} modelId={fid} modelsComplete={modelsComplete} />
        </span>
      ))}
    </span>
  );
}
