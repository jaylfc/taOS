import { PillButton } from "@/components/look";
import { Label } from "@/components/ui";
import { MachineLabel } from "@/components/MachineLabel";
import { MEMORY_TIER_INFO, bestMemoryTierForDevice } from "./memory-tiers";
import type { MemoryWizardStepProps } from "./MemoryWizardStep";

export function MemoryPicker({
  setMemoryPlugin,
  memoryDeviceId,
  setMemoryDeviceId,
  memoryTierId,
  setMemoryTierId,
  memoryInstallTargets,
  memoryDevicesLoaded,
  memorySetupTaskId,
  memorySetupState,
  memorySetupMsg,
  memorySetupError,
  memorySkipModels,
  setMemorySkipModels,
  handleSetup,
  isRunning,
}: MemoryWizardStepProps & { handleSetup: () => void; isRunning: boolean }) {
  // Full picker mode (no default, or user clicked Change)
  const selectedDevice = memoryInstallTargets.find(t => t.name === memoryDeviceId);
  const bestTier = selectedDevice ? bestMemoryTierForDevice(selectedDevice.tier_id) : null;

  return (
    <div className="space-y-4">
      <span className="block text-xs text-shell-text-secondary">Memory Layer</span>

      {/* Device picker */}
      <div>
        <Label className="mb-1.5 block text-xs">Device</Label>
        <div className="flex flex-wrap gap-2">
          {memoryInstallTargets.length === 0 && (
            <span className="text-xs text-shell-text-tertiary">
              {memoryDevicesLoaded ? "No devices available" : "Loading devices…"}
            </span>
          )}
          {memoryInstallTargets.map(t => (
            <button
              key={t.name}
              type="button"
              onClick={() => {
                setMemoryDeviceId(t.name);
                // Auto-suggest the best tier for this device
                if (!memoryTierId) setMemoryTierId(bestMemoryTierForDevice(t.tier_id));
              }}
              className={`px-3 py-1.5 rounded-lg border text-xs transition-colors ${
                memoryDeviceId === t.name
                  ? "border-accent bg-accent/10 text-shell-text"
                  : "border-shell-border bg-shell-bg-deep text-shell-text-secondary hover:bg-shell-surface-active"
              }`}
            >
              <MachineLabel row={t} fallback={t.friendly_name} />
              {t.tier_id && (
                <span className="ml-1.5 opacity-60">{t.tier_id}</span>
              )}
            </button>
          ))}
        </div>
      </div>

      {/* Tier picker, only shown once device is selected */}
      {memoryDeviceId && (
        <div>
          <Label className="mb-1.5 block text-xs">Memory tier</Label>
          <div className="grid grid-cols-3 gap-2">
            {(Object.entries(MEMORY_TIER_INFO) as [string, typeof MEMORY_TIER_INFO[string]][]).map(([key, info]) => {
              const isRecommended = key === bestTier;
              const selected = memoryTierId === key;
              return (
                <button
                  key={key}
                  type="button"
                  onClick={() => setMemoryTierId(key)}
                  className={`p-2.5 rounded-lg border text-left transition-colors ${
                    selected
                      ? "border-accent bg-accent/10"
                      : "border-shell-border bg-shell-bg-deep hover:bg-shell-surface-active"
                  }`}
                >
                  <div className="flex items-center gap-1 mb-0.5">
                    <span className="text-xs font-semibold">{info.label}</span>
                    {isRecommended && !selected && (
                      <span className="px-1 py-0.5 rounded text-xs font-medium bg-[var(--color-shell-hue-green)]/20 text-[var(--color-shell-hue-green)] leading-none">
                        recommended
                      </span>
                    )}
                  </div>
                  <p className="text-xs text-shell-text-tertiary leading-tight">{info.description}</p>
                </button>
              );
            })}
          </div>
        </div>
      )}

      {/* Setup button + progress */}
      {memoryDeviceId && memoryTierId && (
        <div className="space-y-2">
          {!memorySetupTaskId && (
            <>
              <PillButton
                variant="primary"
                className="w-full"
                onClick={handleSetup}
                disabled={isRunning}
              >
                Set up memory layer
              </PillButton>
              <label className="flex min-h-11 cursor-pointer items-center gap-2 text-xs text-shell-text-secondary">
                <input
                  type="checkbox"
                  checked={memorySkipModels}
                  onChange={e => setMemorySkipModels(e.target.checked)}
                  className="size-5 shrink-0 accent-accent"
                />
                Skip model downloads (defer to first memory use)
              </label>
            </>
          )}
          {memorySetupTaskId && (
            <div className={`px-3 py-2 rounded-lg text-xs ${
              memorySetupState === "done"
                ? "bg-[var(--color-shell-hue-green)]/10 border border-[var(--color-shell-hue-green)]/30 text-[var(--color-shell-hue-green)]"
                : memorySetupState === "failed"
                  ? "bg-shell-danger/10 border border-shell-danger/30 text-[var(--color-shell-hue-red)]"
                  : "bg-shell-bg-deep border border-shell-border text-shell-text-secondary"
            }`} role="status" aria-live="polite">
              {memorySetupMsg || "Working…"}
              {memorySetupError && <div className="mt-1 text-[var(--color-shell-hue-red)]">{memorySetupError}</div>}
            </div>
          )}
        </div>
      )}

      {/* Skip link */}
      <button
        type="button"
        onClick={() => setMemoryPlugin(null)}
        className="inline-flex min-h-9 items-center rounded-full px-2 text-[13px] font-semibold text-accent-strong outline-none hover:bg-shell-surface-active focus-visible:ring-2 focus-visible:ring-accent max-md:min-h-11"
      >
        Skip memory for this agent
      </button>
    </div>
  );
}
