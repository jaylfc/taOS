import { MemoryWizardStep } from "./MemoryWizardStep";
import type { DeployWizardState } from "./use-deploy-wizard";

export function MemoryModeStep({ w }: { w: DeployWizardState }) {
  const { memoryMode, setMemoryMode } = w;
  return (
            <div className="space-y-4">
              <div role="group" aria-label="Memory mode" className="grid grid-cols-3 gap-2">
                {([
                  ["both", "Both", "Framework memory + taOSmd"],
                  ["framework", "Framework only", "Native memory, no taOSmd"],
                  ["taosmd", "taOSmd only", "Durable shared memory"],
                ] as const).map(([value, label, desc]) => {
                  const selected = memoryMode === value;
                  return (
                    <button
                      key={value}
                      type="button"
                      onClick={() => setMemoryMode(value)}
                      aria-pressed={selected}
                      className={`p-2.5 rounded-lg border text-left transition-colors ${
                        selected
                          ? "border-accent bg-accent/10"
                          : "border-shell-border bg-shell-bg-deep hover:bg-shell-surface-active"
                      }`}
                    >
                      <div className="text-xs font-semibold">{label}</div>
                      <p className="text-xs text-shell-text-tertiary leading-tight mt-0.5">{desc}</p>
                    </button>
                  );
                })}
              </div>

              <div className="text-xs text-shell-text-tertiary">
                {memoryMode === "both" && "Framework memory holds live working state. taOSmd holds durable facts shared across agents. The agent writes each fact to the right store."}
                {memoryMode === "framework" && "All memory stays in the framework's native store. Fast and local, dies with the container. No taOSmd calls."}
                {memoryMode === "taosmd" && "All memory goes to taOSmd. Durable and searchable across the fleet. Use this when the framework has no native memory."}
              </div>

              {memoryMode !== "framework" && (
                <div className="border-t border-shell-border pt-3">
                  <span className="block text-xs text-shell-text-secondary mb-2">Memory Layer</span>
                  <MemoryWizardStep w={w} onSkip={() => setMemoryMode("framework")} />
                </div>
              )}
            </div>
  );
}
