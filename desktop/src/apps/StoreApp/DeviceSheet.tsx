import { useRef, useState } from "react";
import { createPortal } from "react-dom";
import { Check, Cpu } from "lucide-react";
import { PillButton, RoundButton } from "@/components/look";
import { MachineLabel } from "@/components/MachineLabel";
import { machineName, useComputers } from "@/lib/machines";
import { useFocusTrap } from "@/hooks/use-focus-trap";
import type { InstallTarget } from "./types";

interface Props {
  installTargets: InstallTarget[];
  selected: string[];
  onChange: (next: string[]) => void;
}

function Sheet({ installTargets, selected, onChange, onClose }: Props & { onClose: () => void }) {
  const ref = useRef<HTMLDivElement>(null);
  useFocusTrap(ref, true);
  const toggle = (name: string) => onChange(selected.includes(name) ? selected.filter((n) => n !== name) : [...selected, name]);
  // Clear goes away when pressed: the focus moves first, or Escape would be lost
  const clear = () => {
    ref.current?.querySelector<HTMLElement>("button[aria-pressed]")?.focus();
    onChange([]);
  };
  return createPortal(
    <div className="fixed inset-0 z-[10002] flex flex-col justify-end" onKeyDown={(e) => { if (e.key === "Escape") onClose(); }}>
      <button type="button" tabIndex={-1} aria-hidden="true" onClick={onClose} className="absolute inset-0 bg-shell-bg-deep/70" />
      <div ref={ref} role="dialog" aria-modal="true" aria-label="Filter by device" className="relative flex max-h-[80%] flex-col gap-2 overflow-y-auto rounded-t-3xl bg-shell-bg px-4 pb-[calc(env(safe-area-inset-bottom,0px)+20px)] pt-4 ring-1 ring-shell-border-strong">
        <div className="flex items-center gap-3">
          <h3 className="m-0 min-w-0 flex-1 text-[17px] font-bold text-shell-text">Filter by device</h3>
          {selected.length > 0 && <PillButton onClick={clear}>Clear</PillButton>}
        </div>
        {installTargets.map((d) => {
          const on = selected.includes(d.name);
          return (
            <button key={d.name} type="button" aria-pressed={on} onClick={() => toggle(d.name)} className={`flex min-h-12 items-center gap-3 rounded-[14px] px-3 text-left outline-none focus-visible:ring-2 focus-visible:ring-accent ${on ? "bg-accent-soft" : ""}`}>
              <Cpu aria-hidden size={17} className="shrink-0 text-shell-text/70" />
              <span className="min-w-0 flex-1 truncate text-[15px] text-shell-text"><MachineLabel row={d} fallback={d.friendly_name ?? d.label} /></span>
              {d.tier_id && d.hardware_known !== false && <span className="text-xs text-shell-text/70">{d.tier_id.replace(/^arm-|^x86-|^apple-/, "")}</span>}
              {on && <Check aria-hidden size={17} className="shrink-0 text-accent-strong" />}
            </button>
          );
        })}
        <PillButton variant="primary" onClick={onClose} className="mt-2 h-11">Done</PillButton>
      </div>
    </div>,
    document.body,
  );
}

/** The phone's device filter: a round button that opens a sheet. */
export function DeviceFilter(props: Props) {
  const [open, setOpen] = useState(false);
  const computers = useComputers();
  const only = props.selected.length === 1 ? props.installTargets.find((t) => t.name === props.selected[0]) : undefined;
  const label = props.selected.length === 0 ? "All devices"
    : only ? machineName(only, computers, only.friendly_name ?? only.label)
      : `${props.selected.length} devices`;
  return (
    <>
      <RoundButton icon={Cpu} label={`Filter by device. Current: ${label}`} primary={props.selected.length > 0} onClick={() => setOpen(true)} />
      {open && <Sheet {...props} onClose={() => setOpen(false)} />}
    </>
  );
}
