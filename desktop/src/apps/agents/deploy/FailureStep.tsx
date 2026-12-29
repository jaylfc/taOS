import { Plus } from "lucide-react";
import { Button, Label } from "@/components/ui";
import { ModelPickerModal } from "@/components/ModelPickerModal";
import { FallbackModelRow } from "../DeployWizard.modelBadges";
import type { DeployWizardState } from "./use-deploy-wizard";

export function FailureStep({ w }: { w: DeployWizardState }) {
  const { onWorkerFailure, setOnWorkerFailure, fallbackModels, setFallbackModels, fallbackModelOpen, setFallbackModelOpen, models, modelsLoaded, modelsComplete, selectedModel, kvQuantOptions, kvCacheQuantK, setKvCacheQuantK, kvCacheQuantV, setKvCacheQuantV, kvCacheQuantBoundaryLayers, setKvCacheQuantBoundaryLayers } = w;
  return (
            <div className="space-y-4">
              <span className="block text-xs text-shell-text-secondary mb-2">Worker Failure Policy</span>
              <div>
                <Label htmlFor="agent-failure-policy" className="mb-1.5 block">
                  On worker failure
                </Label>
                <select
                  id="agent-failure-policy"
                  value={onWorkerFailure}
                  onChange={(e) => setOnWorkerFailure(e.target.value as typeof onWorkerFailure)}
                  className="flex h-9 w-full rounded-lg border border-shell-border bg-shell-bg-deep px-3 py-1 text-sm text-shell-text focus-visible:outline-none focus-visible:border-accent/40 focus-visible:ring-2 focus-visible:ring-accent/20 transition-colors"
                  aria-describedby="agent-failure-policy-desc"
                >
                  <option value="pause">Pause (wait for human to intervene)</option>
                  <option value="fallback">Fallback (try alternate models before pausing)</option>
                  <option value="escalate-immediately">Escalate immediately (notify at first sign of trouble)</option>
                </select>
                <p id="agent-failure-policy-desc" className="mt-1 text-xs text-shell-text-tertiary">
                  {onWorkerFailure === "pause" && "Retries briefly, then pauses and notifies you."}
                  {onWorkerFailure === "fallback" && "Retries, falls back to alternate models, then pauses if all fail."}
                  {onWorkerFailure === "escalate-immediately" && "Notifies you as soon as the first retry fails."}
                </p>
              </div>
              <div>
                <Label className="mb-1.5 block">
                  Fallback models{" "}
                  <span className="font-normal text-shell-text-tertiary">(optional, in priority order)</span>
                </Label>
                <div className="space-y-1.5">
                  {fallbackModels.filter(Boolean).map((m, i) => (
                    <FallbackModelRow key={i} models={models} modelId={m} index={i} modelsComplete={modelsComplete} onRemove={() => setFallbackModels(prev => prev.filter((_, j) => j !== i))} />
                  ))}
                  {modelsLoaded && models.filter(mo => mo.id !== selectedModel && !fallbackModels.includes(mo.id)).length > 0 && (
                    <Button
                      variant="outline"
                      size="sm"
                      onClick={() => setFallbackModelOpen(true)}
                      className="w-full"
                    >
                      <Plus size={13} />
                      Add fallback model
                    </Button>
                  )}
                </div>
                <ModelPickerModal
                  open={fallbackModelOpen}
                  onClose={() => setFallbackModelOpen(false)}
                  models={models.filter(mo => mo.id !== selectedModel && !fallbackModels.includes(mo.id))}
                  modelsLoaded={modelsLoaded}
                  title="Add Fallback Model"
                  onSelect={(id) => setFallbackModels(prev => [...prev, id])}
                />
              </div>
              {/* KV cache quant — split K / V / boundary controls.
                  Each sub-control is only rendered when its axis has more than
                  the fp16 baseline. If the cluster has no TurboQuant-capable
                  workers, this whole section is absent from the DOM. */}
              {(kvQuantOptions.k.length > 1 || kvQuantOptions.v.length > 1 || kvQuantOptions.boundary) && (
                <div className="space-y-3">
                  {kvQuantOptions.k.length > 1 && (
                    <div>
                      <Label htmlFor="agent-kv-quant-k" className="mb-1.5 block">
                        K cache bits
                      </Label>
                      <select
                        id="agent-kv-quant-k"
                        value={kvCacheQuantK}
                        onChange={(e) => setKvCacheQuantK(e.target.value)}
                        className="flex h-9 w-full rounded-lg border border-shell-border bg-shell-bg-deep px-3 py-1 text-sm text-shell-text focus-visible:outline-none focus-visible:border-accent/40 focus-visible:ring-2 focus-visible:ring-accent/20 transition-colors"
                        aria-describedby="agent-kv-quant-k-desc"
                      >
                        {kvQuantOptions.k.map((opt) => (
                          <option key={opt} value={opt}>{opt}</option>
                        ))}
                      </select>
                      <p id="agent-kv-quant-k-desc" className="mt-1 text-xs text-shell-text-tertiary">
                        Quantization for the key cache (-ctk). fp16 is the default.
                      </p>
                    </div>
                  )}
                  {kvQuantOptions.v.length > 1 && (
                    <div>
                      <Label htmlFor="agent-kv-quant-v" className="mb-1.5 block">
                        V cache bits
                      </Label>
                      <select
                        id="agent-kv-quant-v"
                        value={kvCacheQuantV}
                        onChange={(e) => setKvCacheQuantV(e.target.value)}
                        className="flex h-9 w-full rounded-lg border border-shell-border bg-shell-bg-deep px-3 py-1 text-sm text-shell-text focus-visible:outline-none focus-visible:border-accent/40 focus-visible:ring-2 focus-visible:ring-accent/20 transition-colors"
                        aria-describedby="agent-kv-quant-v-desc"
                      >
                        {kvQuantOptions.v.map((opt) => (
                          <option key={opt} value={opt}>{opt}</option>
                        ))}
                      </select>
                      <p id="agent-kv-quant-v-desc" className="mt-1 text-xs text-shell-text-tertiary">
                        Quantization for the value cache (-ctv). fp16 is the default.
                      </p>
                    </div>
                  )}
                  {kvQuantOptions.boundary && (
                    <div>
                      <Label htmlFor="agent-kv-boundary-layers" className="mb-1.5 block">
                        Boundary layers
                      </Label>
                      <input
                        id="agent-kv-boundary-layers"
                        type="number"
                        min={0}
                        max={4}
                        step={1}
                        value={kvCacheQuantBoundaryLayers}
                        onChange={(e) => {
                          const v = Math.max(0, Math.min(4, parseInt(e.target.value, 10) || 0));
                          setKvCacheQuantBoundaryLayers(v);
                        }}
                        className="flex h-9 w-full rounded-lg border border-shell-border bg-shell-bg-deep px-3 py-1 text-sm text-shell-text focus-visible:outline-none focus-visible:border-accent/40 focus-visible:ring-2 focus-visible:ring-accent/20 transition-colors"
                        aria-describedby="agent-kv-boundary-layers-desc"
                      />
                      <p id="agent-kv-boundary-layers-desc" className="mt-1 text-xs text-shell-text-tertiary">
                        Number of leading transformer layers kept in fp16 regardless of KV quant setting. Range 0-4.
                      </p>
                    </div>
                  )}
                </div>
              )}
            </div>
  );
}
