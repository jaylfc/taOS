import { useEffect, useRef, useState } from "react";

import { ChevronDown } from "lucide-react";

import type { AgentOption } from "@/lib/compare";

export interface AgentPickerProps {
  /** The currently selected agent display name. */
  value: string;
  /** Agents offered in the dropdown (from /api/agents). */
  options: AgentOption[];
  /** Called with the chosen agent's display name. */
  onSelect: (name: string) => void;
  /** Accessible label for the trigger (e.g. "Agent for pane 1"). */
  label: string;
}

/**
 * Per-pane agent picker for the compare view (taOS #137 design round).
 *
 * A custom listbox rather than a native <select> so the open dropdown renders
 * in the DOM (screenshot-able for the gate) and can carry the app's dark-theme
 * tokens. Closes on outside click or Escape.
 */
export function AgentPicker({ value, options, onSelect, label }: AgentPickerProps) {
  const [open, setOpen] = useState(false);
  const rootRef = useRef<HTMLDivElement | null>(null);

  useEffect(() => {
    if (!open) return;
    const onDocClick = (e: MouseEvent) => {
      if (rootRef.current && !rootRef.current.contains(e.target as Node)) setOpen(false);
    };
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") setOpen(false);
    };
    document.addEventListener("mousedown", onDocClick);
    document.addEventListener("keydown", onKey);
    return () => {
      document.removeEventListener("mousedown", onDocClick);
      document.removeEventListener("keydown", onKey);
    };
  }, [open]);

  // Ensure the current value is always an option (a pane may hold an agent
  // that is not in the loaded list).
  const shown = options.some((o) => o.name === value)
    ? options
    : [{ id: value, name: value }, ...options];

  return (
    <div ref={rootRef} className="relative min-w-0 flex-1">
      <button
        type="button"
        role="combobox"
        aria-label={label}
        aria-expanded={open}
        aria-haspopup="listbox"
        onClick={() => setOpen((v) => !v)}
        className="flex w-full min-w-0 items-center justify-between gap-1 rounded-md bg-shell-surface px-2 py-1 text-sm text-shell-text"
      >
        <span className="truncate">{value}</span>
        <ChevronDown size={13} className="shrink-0 text-shell-text-tertiary" />
      </button>
      {open && (
        <ul
          role="listbox"
          aria-label={label}
          className="absolute left-0 right-0 top-full z-30 mt-1 max-h-48 overflow-y-auto rounded-md border border-shell-border bg-shell-surface py-1 shadow-lg"
        >
          {shown.map((o) => (
            <li key={o.id} role="option" aria-selected={o.name === value}>
              <button
                type="button"
                onClick={() => {
                  onSelect(o.name);
                  setOpen(false);
                }}
                className={`block w-full px-2 py-1 text-left text-sm hover:bg-shell-surface-active ${
                  o.name === value ? "text-accent" : "text-shell-text"
                }`}
              >
                {o.name}
              </button>
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}