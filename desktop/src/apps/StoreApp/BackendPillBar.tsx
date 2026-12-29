// desktop/src/apps/StoreApp/BackendPillBar.tsx
import { useMemo } from "react";
import { FOCUS_INSET, FOCUS_OFF_FILL } from "@/components/look/styles";
import { backendMeta } from "./backends";

interface Props {
  /** Backends available given the currently selected devices. */
  available: string[];
  selected: string[];
  onChange: (next: string[]) => void;
  /** True when no devices are selected — bar should not render at all. */
  disabled?: boolean;
}

export function BackendPillBar({
  available,
  selected,
  onChange,
  disabled,
}: Props) {
  const selectedSet = useMemo(() => new Set(selected), [selected]);

  if (disabled || available.length === 0) return null;

  const toggle = (name: string) => {
    const next = selectedSet.has(name)
      ? selected.filter((n) => n !== name)
      : [...selected, name];
    onChange(next);
  };

  return (
    <div
      className="-mx-1 flex gap-2 overflow-x-auto px-1 py-1.5 items-center"
      role="group"
      aria-label="Filter by backend"
    >
      <span className="mr-1 shrink-0 text-xs font-semibold text-shell-text/70">
        Backend
      </span>
      {available.map((b) => {
        const meta = backendMeta(b);
        const isOn = selectedSet.has(b);
        return (
          <button
            key={b}
            type="button"
            aria-pressed={isOn}
            onClick={() => toggle(b)}
            className={`inline-flex h-[30px] shrink-0 items-center gap-1 whitespace-nowrap rounded-full px-3 text-xs font-semibold max-md:h-11 ${
              isOn ? `bg-accent text-on-accent ${FOCUS_OFF_FILL}` : `bg-shell-surface-active text-shell-text ${FOCUS_INSET}`
            }`}
          >
            <span aria-hidden="true">{meta.icon}</span>
            <span>{meta.label}</span>
          </button>
        );
      })}
    </div>
  );
}
