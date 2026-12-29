import { useEffect, useRef, useState } from "react";
import { ListFilter } from "lucide-react";
import { PillButton, Toggle } from "@/components/look";
import styles from "./BoardToolbar.module.css";
import type { Filters } from "./types";

export interface BoardFiltersProps {
  value: Filters;
  onChange: (f: Filters) => void;
  /** Drawn in place, without the button: the phone's sheet. */
  open?: boolean;
}

const PRIORITIES = ["Urgent", "High", "Normal", "Low"];

export function BoardFilters({ value, onChange, open: always }: BoardFiltersProps) {
  const [open, setOpen] = useState(false);
  const root = useRef<HTMLDivElement>(null);
  const button = useRef<HTMLButtonElement>(null);
  const active = value.priorities.length + (value.hideClosed ? 1 : 0);
  const togglePriority = (p: number) => {
    const next = value.priorities.includes(p) ? value.priorities.filter((x) => x !== p) : [...value.priorities, p];
    onChange({ ...value, priorities: next });
  };
  useEffect(() => {
    if (!open) return;
    const away = (e: PointerEvent) => { if (!root.current?.contains(e.target as Node)) setOpen(false); };
    document.addEventListener("pointerdown", away);
    return () => document.removeEventListener("pointerdown", away);
  }, [open]);

  const body = (
    <>
      <div className={styles.popRow}>
        <span>Hide finished</span>
        <Toggle label="Hide finished" checked={value.hideClosed} onChange={(hideClosed) => onChange({ ...value, hideClosed })} />
      </div>
      <div className={styles.chipRow} role="group" aria-label="Priority">
        {PRIORITIES.map((name, p) => (
          <button key={name} type="button" aria-pressed={value.priorities.includes(p)}
            className={`${styles.chip} ${value.priorities.includes(p) ? styles.chipOn : ""}`} onClick={() => togglePriority(p)}>
            {name}
          </button>
        ))}
      </div>
    </>
  );
  if (always) return <div className="mb-3 flex flex-col gap-3">{body}</div>;

  return (
    <div
      ref={root}
      className={styles.filterWrap}
      onKeyDown={(e) => { if (e.key === "Escape" && open) { e.stopPropagation(); setOpen(false); button.current?.focus(); } }}
    >
      <PillButton ref={button} icon={ListFilter} aria-expanded={open} onClick={() => setOpen((o) => !o)}>
        {active > 0 ? `Filter, ${active}` : "Filter"}
      </PillButton>
      {open && <div role="dialog" aria-label="Filters" className={styles.popover}>{body}</div>}
    </div>
  );
}
