import type { ReactNode } from "react";
import { SignalHigh, SignalMedium, SignalLow, SignalZero } from "lucide-react";
import { Card, CardContent } from "@/components/ui";
import { STATUS_LABEL, STATUS_PILL_CLASS, bleSignalLevel, type WorkerStatus } from "@/lib/cluster";

export function StatusPill({ status }: { status: WorkerStatus }) {
  return (
    <span
      className={`text-[10px] px-1.5 py-0.5 rounded-full font-semibold border ${STATUS_PILL_CLASS[status]}`}
      aria-label={`Status: ${STATUS_LABEL[status]}`}
    >
      {STATUS_LABEL[status]}
    </span>
  );
}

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

export function LabelValue({ label, value }: { label: string; value: ReactNode }) {
  return (
    <div className="flex flex-col gap-0.5">
      <span className="text-[10px] uppercase tracking-wide text-shell-text-tertiary">{label}</span>
      <span className="text-[12px] text-shell-text">{value ?? "\u2014"}</span>
    </div>
  );
}

export function Section({
  title,
  icon,
  children,
}: {
  title: string;
  icon: ReactNode;
  children: ReactNode;
}) {
  return (
    <Card className="p-4">
      <CardContent className="p-0">
        <div className="flex items-center gap-2 mb-3">
          {icon}
          <h3 className="text-xs font-semibold text-shell-text">{title}</h3>
        </div>
        {children}
      </CardContent>
    </Card>
  );
}
