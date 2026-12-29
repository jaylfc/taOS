import { SignalHigh, SignalMedium, SignalLow, SignalZero } from "lucide-react";
import { bleSignalLevel } from "@/lib/cluster";

/** Small badge marking a node that was paired over Bluetooth and never runs jobs. */
export function DeviceBadge() {
  return (
    <span
      className="text-[10px] px-1.5 py-0.5 rounded-full bg-white/[0.05] border border-white/10 text-shell-text-tertiary font-semibold"
      aria-label="Device"
      title="Paired device -- does not run jobs"
    >
      Device
    </span>
  );
}

export function BleSignalIcon({ rssi }: { rssi?: number }) {
  const level = bleSignalLevel(rssi);
  const label = `Signal: ${level}`;
  if (level === "strong") return <SignalHigh size={12} className="text-emerald-300" aria-label={label} />;
  if (level === "medium") return <SignalMedium size={12} className="text-amber-300" aria-label={label} />;
  if (level === "weak") return <SignalLow size={12} className="text-red-300" aria-label={label} />;
  return <SignalZero size={12} className="text-shell-text-tertiary" aria-label={label} />;
}
