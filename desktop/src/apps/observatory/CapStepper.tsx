import { Minus, Plus } from "lucide-react";
import { RoundButton } from "@/components/look";
import { MAX_CAP } from "./types";

export function CapStepper({
  value,
  busy,
  label,
  onChange,
}: {
  value: number | null;
  busy: boolean;
  label: string;
  onChange: (next: number | null) => void;
}) {
  return (
    <div className="flex items-center gap-1.5">
      <RoundButton
        icon={Minus}
        label={`Lower ${label}`}
        onClick={() => value != null && value > 1 && onChange(value - 1)}
        disabled={busy || value == null || value <= 1}
      />
      <span
        className="min-w-[3.5rem] text-center text-sm font-medium text-shell-text tabular-nums"
        aria-label={`${label} value`}
      >
        {value == null ? "No cap" : value}
      </span>
      <RoundButton
        icon={Plus}
        label={`Raise ${label}`}
        onClick={() => onChange(Math.min(MAX_CAP, (value ?? 0) + 1))}
        disabled={busy || (value != null && value >= MAX_CAP)}
      />
    </div>
  );
}
