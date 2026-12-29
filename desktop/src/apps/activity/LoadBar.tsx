import { colourForLoad } from "./format";

export function LoadBar({ value, label, unit = "%" }: { value: number | null; label?: string; unit?: string }) {
  if (value === null) {
    return null;
  }
  return (
    <div className="flex items-center gap-2">
      {label && <span className="text-[10px] text-shell-text-tertiary w-12 shrink-0">{label}</span>}
      <div className="flex-1 h-1.5 rounded-full bg-white/5 overflow-hidden">
        <div
          className="h-full transition-all rounded-full"
          style={{ width: `${Math.min(100, Math.max(0, value))}%`, backgroundColor: colourForLoad(value) }}
        />
      </div>
      <span className="text-[10px] text-shell-text-secondary w-10 text-right tabular-nums">
        {value.toFixed(0)}{unit}
      </span>
    </div>
  );
}
