// desktop/src/apps/StoreApp/DevicePillBar.tsx
import { FOCUS_INSET, FOCUS_OFF_FILL } from "@/components/look/styles";
import { MachineLabel } from "@/components/MachineLabel";
import { useMemo } from "react";
import { X } from "lucide-react";
import type { InstallTarget } from "./types";

export { TargetOptions } from "@/components/MachineLabel";

/** Banner rendered above the catalog when one or more selected devices have unknown hardware. */
export function UnknownHardwareBanner({ devices }: { devices: InstallTarget[] }) {
  const unknownNames = devices
    .filter((d) => d.hardware_known === false)
    .map((d) => d.friendly_name ?? d.label);
  if (unknownNames.length === 0) return null;
  const names = unknownNames.join(", ");
  return (
    <div
      role="status"
      aria-live="polite"
      className="flex items-center gap-2 mb-2 rounded-[14px] bg-shell-surface px-3.5 py-2.5 text-[13px] text-shell-hue-orange"
    >
      <span aria-hidden="true">?</span>
      <span>
        Selected {unknownNames.length === 1 ? "device" : "devices"}{" "}
        <strong>{names}</strong>{" "}
        {unknownNames.length === 1 ? "has" : "have"} unknown hardware — register{" "}
        {unknownNames.length === 1 ? "it" : "them"} via the Cluster app to filter
        accurately. Showing all models for now.
      </span>
    </div>
  );
}

interface Props {
  devices: InstallTarget[];
  selected: string[]; // device names
  onChange: (next: string[]) => void;
  loading?: boolean;
  /** When true, render skeleton pills (initial load). */
  showSkeleton?: boolean;
}

export function DevicePillBar({
  devices,
  selected,
  onChange,
  showSkeleton,
}: Props) {
  const selectedSet = useMemo(() => new Set(selected), [selected]);

  if (showSkeleton) {
    return (
      <div className="flex gap-2 overflow-x-auto py-2" aria-busy="true">
        {[0, 1, 2].map((i) => (
          <div
            key={i}
            className="h-7 w-24 rounded-full bg-shell-surface-active animate-pulse motion-reduce:animate-none shrink-0"
          />
        ))}
      </div>
    );
  }

  if (devices.length === 0) return null;

  const toggle = (name: string) => {
    const next = selectedSet.has(name)
      ? selected.filter((n) => n !== name)
      : [...selected, name];
    onChange(next);
  };

  const clear = () => onChange([]);

  return (
    <div
      className="-mx-1 flex gap-2 overflow-x-auto px-1 py-2 items-center"
      role="group"
      aria-label="Filter by device"
    >
      {devices.map((d) => {
        const isOn = selectedSet.has(d.name);
        const hardwareUnknown = d.hardware_known === false;
        const tierBadge = hardwareUnknown
          ? "?"
          : (d.tier_id?.replace(/^arm-|^x86-|^apple-/, "") ?? "");
        const tooltip = hardwareUnknown
          ? "Hardware unknown — register this worker via the Cluster app to see compatibility"
          : undefined;
        return (
          <button
            key={d.name}
            type="button"
            aria-pressed={isOn}
            title={tooltip}
            onClick={() => toggle(d.name)}
            className={`inline-flex h-[30px] shrink-0 items-center gap-1.5 whitespace-nowrap rounded-full px-3.5 text-[13px] font-semibold ${
              isOn ? `bg-accent text-on-accent ${FOCUS_OFF_FILL}` : `bg-shell-surface-active text-shell-text ${FOCUS_INSET}`
            }`}
          >
            <span><MachineLabel row={d} fallback={d.friendly_name ?? d.label} /></span>
            {tierBadge && (
              <span
                className="text-[11px] font-medium"
                aria-label={hardwareUnknown ? "hardware unknown" : undefined}
              >
                {tierBadge}
              </span>
            )}
          </button>
        );
      })}
      {selected.length > 0 && (
        <button
          type="button"
          onClick={clear}
          aria-label="Clear device filter"
          className="inline-flex h-[30px] shrink-0 items-center gap-1 rounded-full px-2.5 text-xs text-shell-text/70 outline-none hover:text-shell-text focus-visible:ring-2 focus-visible:ring-inset focus-visible:ring-accent"
        >
          <X size={12} />
          Clear
        </button>
      )}
    </div>
  );
}
