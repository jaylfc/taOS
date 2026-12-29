import { Button } from "@/components/ui";
import { ModelPickerFlow } from "@/components/ModelPickerFlow";
import { ModelHostBadge } from "../DeployWizard.modelBadges";
import type { DeployWizardState } from "./use-deploy-wizard";

export function ModelStep({ w }: { w: DeployWizardState }) {
  const { selectedModel, setSelectedModel, models, modelsLoaded, modelsComplete, modelsRefreshing, modelsCachedAt, handleRefreshModels, openProvidersApp, setStep } = w;
  return (
            <div className="space-y-2">
              {selectedModel ? (
                /* Summary card — shown after a model is picked */
                <div>
                  <span className="block text-xs text-shell-text-secondary mb-2">Selected Model</span>
                  <div className="px-4 py-3 rounded-lg border border-accent/30 bg-accent/5 flex items-start justify-between gap-2">
                    <div className="min-w-0">
                      <div className="flex items-center gap-1.5 min-w-0">
                        <div className="text-sm font-medium truncate">
                          {models.find(m => m.id === selectedModel)?.name ?? selectedModel}
                        </div>
                        <ModelHostBadge models={models} modelId={selectedModel} modelsComplete={modelsComplete} />
                      </div>
                      <div className="text-xs text-shell-text-tertiary mt-0.5">{selectedModel}</div>
                    </div>
                    <button
                      onClick={() => setSelectedModel("")}
                      className="text-xs text-shell-text-tertiary hover:text-shell-text shrink-0 mt-0.5 transition-colors"
                    >
                      Change
                    </button>
                  </div>
                </div>
              ) : (
                /* Tiered picker — source → provider → list */
                <>
                  {modelsLoaded && models.length === 0 && (
                    <div className="mb-3 px-3 py-2.5 rounded-lg border border-[var(--color-shell-hue-orange)]/20 bg-[var(--color-shell-hue-orange)]/5 flex items-start gap-2.5">
                      <span className="text-[var(--color-shell-hue-orange)] shrink-0 mt-0.5 text-xs leading-none">!</span>
                      <div className="flex-1 min-w-0">
                        <p className="text-xs text-shell-text-secondary">
                          You haven't added a provider yet — models appear here once a provider is configured.
                        </p>
                      </div>
                      <Button
                        variant="ghost"
                        size="sm"
                        onClick={openProvidersApp}
                        className="shrink-0 text-xs h-auto py-0.5 px-2 text-[var(--color-shell-hue-orange)] hover:text-[var(--color-shell-hue-orange)]"
                      >
                        Add Provider
                      </Button>
                    </div>
                  )}
                  <ModelPickerFlow
                    models={models}
                    modelsLoaded={modelsLoaded}
                    onSelect={(id) => setSelectedModel(id)}
                    onBack={() => setStep(2)}
                    onRefresh={handleRefreshModels}
                    refreshing={modelsRefreshing}
                    cachedAt={modelsCachedAt}
                  />
                </>
              )}
            </div>
  );
}
