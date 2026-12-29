import { useEffect } from "react";
import { MemoryPicker } from "./MemoryPicker";

export interface MemoryWizardStepProps {
  memoryPlugin: "taosmd" | null;
  setMemoryPlugin: (v: "taosmd" | null) => void;
  memoryDeviceId: string | null;
  setMemoryDeviceId: (v: string | null) => void;
  memoryTierId: string | null;
  setMemoryTierId: (v: string | null) => void;
  memoryDefault: { device_id: string; tier_id: string; tier_name: string; models_skipped?: boolean } | null | "none";
  setMemoryDefault: (v: { device_id: string; tier_id: string; tier_name: string; models_skipped?: boolean } | null | "none") => void;
  memoryInstallTargets: Array<{ name: string; friendly_name: string; tier_id: string }>;
  setMemoryInstallTargets: (v: Array<{ name: string; friendly_name: string; tier_id: string }>) => void;
  memoryDevicesLoaded: boolean;
  setMemoryDevicesLoaded: (v: boolean) => void;
  memorySetupTaskId: string | null;
  setMemorySetupTaskId: (v: string | null) => void;
  memorySetupState: string;
  setMemorySetupState: (v: string) => void;
  memorySetupMsg: string;
  setMemorySetupMsg: (v: string) => void;
  memorySetupError: string | null;
  setMemorySetupError: (v: string | null) => void;
  memoryPickerMode: "default" | "picker";
  setMemoryPickerMode: (v: "default" | "picker") => void;
  memorySkipModels: boolean;
  setMemorySkipModels: (v: boolean) => void;
}

export function MemoryWizardStep(props: MemoryWizardStepProps) {
  const {
  memoryPlugin,
  setMemoryPlugin,
  memoryDeviceId,
  memoryTierId,
  memoryDefault,
  setMemoryDefault,
  setMemoryInstallTargets,
  setMemoryDevicesLoaded,
  memorySetupTaskId,
  setMemorySetupTaskId,
  memorySetupState,
  setMemorySetupState,
  setMemorySetupMsg,
  setMemorySetupError,
  memoryPickerMode,
  setMemoryPickerMode,
  memorySkipModels,
} = props;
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

  // Poll setup task progress
  useEffect(() => {
    if (!memorySetupTaskId) return;
    if (memorySetupState === "done" || memorySetupState === "failed") return;

    const interval = setInterval(async () => {
      try {
        const r = await fetch(`/api/taosmd/setup/${memorySetupTaskId}`, { headers: { Accept: "application/json" } });
        if (!r.ok) return;
        const data = await r.json();
        setMemorySetupState(data.state ?? "pending");
        setMemorySetupMsg(data.message ?? "");
        setMemorySetupError(data.error ?? null);
      } catch { /* ignore */ }
    }, 2000);
    return () => clearInterval(interval);
  }, [memorySetupTaskId, memorySetupState, setMemorySetupState, setMemorySetupMsg, setMemorySetupError]);

  async function handleSetup() {
    if (!memoryDeviceId || !memoryTierId) return;
    setMemorySetupState("pending");
    setMemorySetupMsg("Queued…");
    setMemorySetupError(null);
    try {
      const r = await fetch("/api/taosmd/setup", {
        method: "POST",
        headers: { "Content-Type": "application/json", Accept: "application/json" },
        body: JSON.stringify({ device_id: memoryDeviceId, tier: memoryTierId, skip_models: memorySkipModels }),
      });
      if (!r.ok) {
        const err = await r.json().catch(() => ({}));
        setMemorySetupState("failed");
        setMemorySetupError(err?.error ?? "Setup request failed");
        return;
      }
      const { task_id } = await r.json();
      setMemorySetupTaskId(task_id);
      // Save the default optimistically
      await fetch("/api/taosmd/default", {
        method: "PUT",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ device_id: memoryDeviceId, tier_id: memoryTierId }),
      }).catch(() => { /* best-effort */ });
    } catch (e) {
      setMemorySetupState("failed");
      setMemorySetupError(e instanceof Error ? e.message : "Network error");
    }
  }

  const isRunning = memorySetupTaskId !== null && memorySetupState !== "done" && memorySetupState !== "failed";

  // "Has default" mode
  if (memoryPlugin !== null && memoryPickerMode === "default" && memoryDefault !== null && memoryDefault !== "none") {
    const def = memoryDefault;
    if (def.models_skipped) {
      return (
        <div className="space-y-3">
          <span className="block text-xs text-shell-text-secondary mb-2">Memory Layer</span>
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
                onClick={() => setMemoryPlugin(null)}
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
        <span className="block text-xs text-shell-text-secondary mb-2">Memory Layer</span>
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
              onClick={() => setMemoryPlugin(null)}
              className="inline-flex min-h-9 items-center rounded-full px-2 text-[13px] font-semibold text-accent-strong outline-none hover:bg-shell-surface-active focus-visible:ring-2 focus-visible:ring-accent max-md:min-h-11"
            >
              Skip memory for this agent
            </button>
          </div>
        </div>
      </div>
    );
  }

  // "Skipped" mode, user pressed "Skip"
  if (memoryPlugin === null) {
    return (
      <div className="space-y-3">
        <span className="block text-xs text-shell-text-secondary mb-2">Memory Layer</span>
        <div className="px-4 py-3 rounded-lg border border-shell-border bg-shell-bg-deep">
          <div className="text-sm font-medium text-shell-text-tertiary">Memory skipped for this agent</div>
          <div className="text-xs text-shell-text-tertiary mt-0.5">
            The agent will not have persistent memory. You can enable it later in agent settings.
          </div>
        </div>
        <button
          type="button"
          onClick={() => setMemoryPlugin("taosmd")}
          className="inline-flex min-h-9 items-center rounded-full px-2 text-[13px] font-semibold text-accent-strong outline-none hover:bg-shell-surface-active focus-visible:ring-2 focus-visible:ring-accent max-md:min-h-11"
        >
          Enable memory
        </button>
      </div>
    );
  }
  return <MemoryPicker {...props} handleSetup={handleSetup} isRunning={isRunning} />;
}
