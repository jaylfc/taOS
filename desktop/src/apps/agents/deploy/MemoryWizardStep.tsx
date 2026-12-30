import { useEffect } from "react";
import { MemoryPicker } from "./MemoryPicker";
import type { DeployWizardState } from "./use-deploy-wizard";

export interface MemoryWizardStepProps {
  w: DeployWizardState;
  /** "Skip memory for this agent": the same as choosing Framework only. */
  onSkip: () => void;
}

export function MemoryWizardStep(props: MemoryWizardStepProps) {
  const { w, onSkip } = props;
  const {
    memoryDefault,
    setMemoryDefault,
    setMemoryInstallTargets,
    setMemoryDevicesLoaded,
    memoryPickerMode,
    setMemoryPickerMode,
  } = w;
  // Fetch default + install targets once on mount
  useEffect(() => {
    // Fetch user's saved default
    fetch("/api/taosmd/default", { headers: { Accept: "application/json" } })
      .then(r => r.ok ? r.json() : null)
      .then(data => {
        if (data?.device_id) {
          setMemoryDefault(data as { device_id: string; tier_id: string; tier_name: string; models_skipped?: boolean });
        } else {
          setMemoryDefault("none");
          setMemoryPickerMode("picker");
        }
      })
      .catch(() => { setMemoryDefault("none"); setMemoryPickerMode("picker"); });

    // Fetch install targets for device picker
    fetch("/api/cluster/install-targets", { headers: { Accept: "application/json" } })
      .then(r => r.ok ? r.json() : [])
      .then((data: Array<{ name: string; friendly_name: string; tier_id: string }>) => {
        setMemoryInstallTargets(Array.isArray(data) ? data : []);
      })
      .catch(() => setMemoryInstallTargets([]))
      .finally(() => setMemoryDevicesLoaded(true));
  // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  // "Has default" mode
  if (memoryPickerMode === "default" && memoryDefault !== null && memoryDefault !== "none") {
    const def = memoryDefault;
    if (def.models_skipped) {
      return (
        <div className="space-y-3">
          <div className="px-4 py-3 rounded-lg border border-[var(--color-shell-hue-orange)]/30 bg-[var(--color-shell-hue-orange)]/5 flex items-start justify-between gap-2">
            <div>
              <div className="text-sm font-medium">Models deferred</div>
              <div className="text-xs text-shell-text-secondary mt-0.5">
                {def.tier_name} on {def.device_id}, download now to enable memory search
              </div>
            </div>
            <div className="flex flex-col items-end gap-1 shrink-0">
              <button
                type="button"
                onClick={() => setMemoryPickerMode("picker")}
                className="inline-flex min-h-9 items-center rounded-full px-2 text-[13px] font-semibold text-accent-strong outline-none hover:bg-shell-surface-active focus-visible:ring-2 focus-visible:ring-accent max-md:min-h-11"
              >
                Download now
              </button>
              <button
                type="button"
                onClick={onSkip}
                className="inline-flex min-h-9 items-center rounded-full px-2 text-[13px] font-semibold text-accent-strong outline-none hover:bg-shell-surface-active focus-visible:ring-2 focus-visible:ring-accent max-md:min-h-11"
              >
                Skip memory for this agent
              </button>
            </div>
          </div>
        </div>
      );
    }
    return (
      <div className="space-y-3">
        <div className="px-4 py-3 rounded-lg border border-accent/30 bg-accent/5 flex items-start justify-between gap-2">
          <div>
            <div className="text-sm font-medium">taOSmd memory enabled</div>
            <div className="text-xs text-shell-text-secondary mt-0.5">
              {def.tier_name} on {def.device_id}
            </div>
          </div>
          <div className="flex flex-col items-end gap-1 shrink-0">
            <button
              type="button"
              onClick={() => setMemoryPickerMode("picker")}
              className="inline-flex min-h-9 items-center rounded-full px-2 text-[13px] font-semibold text-accent-strong outline-none hover:bg-shell-surface-active focus-visible:ring-2 focus-visible:ring-accent max-md:min-h-11"
            >
              Change
            </button>
            <button
              type="button"
              onClick={onSkip}
              className="inline-flex min-h-9 items-center rounded-full px-2 text-[13px] font-semibold text-accent-strong outline-none hover:bg-shell-surface-active focus-visible:ring-2 focus-visible:ring-accent max-md:min-h-11"
            >
              Skip memory for this agent
            </button>
          </div>
        </div>
      </div>
    );
  }

  return <MemoryPicker {...props} />;
}
