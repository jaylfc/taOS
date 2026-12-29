import { MemoryWizardStep } from "./MemoryWizardStep";
import type { DeployWizardState } from "./use-deploy-wizard";

export function MemoryModeStep({ w }: { w: DeployWizardState }) {
  const { memoryMode, setMemoryMode, memoryPlugin, setMemoryPlugin, memoryDeviceId, setMemoryDeviceId, memoryTierId, setMemoryTierId, memoryDefault, setMemoryDefault, memoryInstallTargets, setMemoryInstallTargets, memoryDevicesLoaded, setMemoryDevicesLoaded, memorySetupTaskId, setMemorySetupTaskId, memorySetupState, setMemorySetupState, memorySetupMsg, setMemorySetupMsg, memorySetupError, setMemorySetupError, memoryPickerMode, setMemoryPickerMode, memorySkipModels, setMemorySkipModels } = w;
  return (
            <div className="space-y-4">
              <span className="block text-xs text-shell-text-secondary mb-2">Memory Mode</span>
              <div className="grid grid-cols-3 gap-2">
                {([
                  ["both", "Both", "Framework memory + taOSmd"],
                  ["framework", "Framework only", "Native memory, no taOSmd"],
                  ["taosmd", "taOSmd only", "Durable shared memory"],
                ] as const).map(([value, label, desc]) => {
                  const needsTaosmd = value === "both" || value === "taosmd";
                  const disabled = needsTaosmd && memoryPlugin === null;
                  const selected = (memoryPlugin === null ? "framework" : memoryMode) === value;
                  return (
                    <button
                      key={value}
                      type="button"
                      onClick={() => setMemoryMode(value)}
                      disabled={disabled}
                      title={disabled ? "needs the taOSmd memory layer" : undefined}
                      className={`p-2.5 rounded-lg border text-left transition-colors ${
                        disabled
                          ? "border-shell-border bg-shell-bg-deep opacity-50 cursor-not-allowed"
                          : selected
                            ? "border-accent bg-accent/10"
                            : "border-shell-border bg-shell-bg-deep hover:bg-shell-surface-active"
                      }`}
                    >
                      <div className="text-xs font-semibold">{label}</div>
                      <p className="text-[10px] text-shell-text-tertiary leading-tight mt-0.5">{desc}</p>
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
                  <MemoryWizardStep
                    memoryPlugin={memoryPlugin}
                    setMemoryPlugin={setMemoryPlugin}
                    memoryDeviceId={memoryDeviceId}
                    setMemoryDeviceId={setMemoryDeviceId}
                    memoryTierId={memoryTierId}
                    setMemoryTierId={setMemoryTierId}
                    memoryDefault={memoryDefault}
                    setMemoryDefault={setMemoryDefault}
                    memoryInstallTargets={memoryInstallTargets}
                    setMemoryInstallTargets={setMemoryInstallTargets}
                    memoryDevicesLoaded={memoryDevicesLoaded}
                    setMemoryDevicesLoaded={setMemoryDevicesLoaded}
                    memorySetupTaskId={memorySetupTaskId}
                    setMemorySetupTaskId={setMemorySetupTaskId}
                    memorySetupState={memorySetupState}
                    setMemorySetupState={setMemorySetupState}
                    memorySetupMsg={memorySetupMsg}
                    setMemorySetupMsg={setMemorySetupMsg}
                    memorySetupError={memorySetupError}
                    setMemorySetupError={setMemorySetupError}
                    memoryPickerMode={memoryPickerMode}
                    setMemoryPickerMode={setMemoryPickerMode}
                    memorySkipModels={memorySkipModels}
                    setMemorySkipModels={setMemorySkipModels}
                  />
                </div>
              )}
            </div>
  );
}
