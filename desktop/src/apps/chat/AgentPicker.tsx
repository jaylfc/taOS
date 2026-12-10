import { useEffect, useLayoutEffect, useRef, useState } from "react";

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
  /** Extra classes on the trigger (e.g. a min-width floor for pane headers). */
  triggerClassName?: string;
}

/** Height the open listbox needs (max-h-48 = 12rem = 192px + margin). */
const LISTBOX_HEIGHT = 200;

/**
 * Per-pane agent picker for the compare view (taOS #137 design round).
 *
 * A custom listbox rather than a native <select> so the open dropdown renders
 * in the DOM (screenshot-able for the gate) and can carry the app's dark-theme
 * tokens. The list surface is OPAQUE (the shell-surface token is translucent
 * white, so pane content would show through): it layers the opaque
 * shell-bg-deep base with a strong border, shadow, and a z-index above pane
 * content. On phones it flips upward when the trigger sits near the viewport
 * bottom so the list stays inside the viewport. Closes on outside click or
 * Escape.
 */
export function AgentPicker({ value, options, onSelect, label, triggerClassName }: AgentPickerProps) {
  const [open, setOpen] = useState(false);
  const [dropUp, setDropUp] = useState(false);
  const rootRef = useRef<HTMLDivElement | null>(null);

  useLayoutEffect(() => {
    if (!open) return;
    // Decide the drop direction from the trigger's position so the list stays
    // inside the viewport on phone (and any short window).
    const el = rootRef.current;
    if (!el) return;
    const rect = el.getBoundingClientRect();
    const spaceBelow = window.innerHeight - rect.bottom;
    setDropUp(spaceBelow < LISTBOX_HEIGHT && rect.top > LISTBOX_HEIGHT);
  }, [open]);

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
    <div ref={rootRef} className={`relative min-w-0 ${triggerClassName ? "" : "flex-1"}`}>
      <button
        type="button"
        role="combobox"
        aria-label={label}
        aria-expanded={open}
        aria-haspopup="listbox"
        onClick={() => setOpen((v) => !v)}
        className={`flex w-full min-w-0 items-center justify-between gap-1 rounded-md bg-shell-surface px-2 py-1 text-sm text-shell-text ${triggerClassName ?? ""}`}
      >
        <span className="truncate">{value}</span>
        <ChevronDown size={13} className="shrink-0 text-shell-text-tertiary" />
      </button>
      {open && (
        <ul
          role="listbox"
          aria-label={label}
          className={`absolute left-0 right-0 z-50 mt-1 max-h-48 overflow-y-auto rounded-md border border-shell-border-strong bg-shell-bg-deep py-1 shadow-xl ${
            dropUp ? "bottom-full mb-1 mt-0" : "top-full"
          }`}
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