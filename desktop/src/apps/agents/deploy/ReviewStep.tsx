import { ModelHostBadge, ReviewFallbacksValue } from "../DeployWizard.modelBadges";
import { AdvancedSettings } from "./AdvancedSettings";
import type { DeployWizardState } from "./use-deploy-wizard";

export function ReviewStep({ w }: { w: DeployWizardState }) {
  const { name, color, emoji, frameworks, selectedFramework, models, selectedModel, modelsComplete, memoryPlugin, memoryTierId, memoryDeviceId, memoryMode, memory, cpus, canReadUserMemory, onWorkerFailure, fallbackModels, kvQuantOptions, kvCacheQuantK, kvCacheQuantV, kvCacheQuantBoundaryLayers } = w;
  return (
            <div className="space-y-3">
              <span className="block text-xs text-shell-text-secondary mb-2">Review Configuration</span>
              <div className="rounded-lg bg-shell-bg-deep border border-shell-border divide-y divide-shell-border">
                {[
                  ["Name", name],
                  ["Color", color],
                  ["Emoji", emoji.trim() || "unknown"],
                  ["Framework", frameworks.find((f) => f.id === selectedFramework)?.name ?? selectedFramework],
                  ["Model", models.find((m) => m.id === selectedModel)?.name ?? selectedModel],
                  ["Memory layer", memoryPlugin === null ? "Skipped" : memoryTierId ? `taOSmd · ${memoryTierId} on ${memoryDeviceId}` : "taOSmd (global default)"],
                  ["Memory mode", memoryMode],
                  ["RAM limit", memory ? (parseInt(memory, 10) >= 1024 ? `${Math.round(parseInt(memory, 10) / 1024)} GB` : `${memory} MB`) : "Unlimited"],
                  ["CPUs", cpus ? `${cpus} Core${cpus !== "1" ? "s" : ""}` : "Unlimited"],
                  ["User Memory", canReadUserMemory ? "Allowed (read-only)" : "Denied"],
                  ["On failure", onWorkerFailure],
                  ["Fallbacks", fallbackModels.filter(Boolean).join(", ") || "none"],
                  // Only include KV quant rows in the review when the cluster
                  // actually offered a choice, avoids surfacing fp16-only
                  // entries that would confuse users who never saw the controls.
                  ...(kvQuantOptions.k.length > 1 ? [["K cache bits", kvCacheQuantK]] : []),
                  ...(kvQuantOptions.v.length > 1 ? [["V cache bits", kvCacheQuantV]] : []),
                  ...(kvQuantOptions.boundary ? [["Boundary layers", String(kvCacheQuantBoundaryLayers)]] : []),
                ].map(([label, value]) => (
                  <div key={label} className="flex items-center justify-between px-4 py-2.5">
                    <span className="text-xs text-shell-text-secondary">{label}</span>
                    <span className="text-sm font-medium flex items-center gap-1.5">
                      {label === "Color" && (
                        <span className="w-3 h-3 rounded-full inline-block" style={{ backgroundColor: value }} />
                      )}
                      {label === "Fallbacks" && fallbackModels.filter(Boolean).length > 0 ? (
                        <ReviewFallbacksValue models={models} fallbackModels={fallbackModels} modelsComplete={modelsComplete} />
                      ) : (
                        value
                      )}
                      {label === "Model" && <ModelHostBadge models={models} modelId={selectedModel} modelsComplete={modelsComplete} />}
                    </span>
                  </div>
                ))}
              </div>

              <AdvancedSettings w={w} />
            </div>
  );
}
