import { Search, Check, Package, ChevronRight, Cpu, ArrowDownToLine } from "lucide-react";
import type { CatalogApp, InstallTarget } from "./types";
import { MachineLabel } from "@/components/MachineLabel";
import { AppRowList } from "./mobile-cards";

/* ------------------------------------------------------------------
   SectionView - a plain App Store list for Apps / Agents / Updates
   ------------------------------------------------------------------ */

export function SectionView({ title, apps, onInstall, installTargets, empty, onBrowse, runtimeHosts = {} }: {
  title: string; apps: CatalogApp[]; onInstall: (id: string) => void; installTargets: InstallTarget[];
  empty: { icon: React.ReactNode; line: string }; onBrowse: () => void;
  runtimeHosts?: Record<string, string | null>;
}) {
  if (apps.length === 0) {
    return (
      <div className="flex flex-col items-center justify-center gap-3 px-8 py-20 text-center">
        <span className="text-shell-text-tertiary">{empty.icon}</span>
        <p className="text-[15px] text-shell-text-secondary">{empty.line}</p>
        <button
          type="button"
          onClick={onBrowse}
          className="mt-1 inline-flex items-center gap-1 text-[14px] font-semibold active:opacity-60"
          style={{ color: "var(--color-accent-strong)" }}
        >
          Browse Discover <ChevronRight className="w-4 h-4" />
        </button>
      </div>
    );
  }
  return (
    <div className="px-4 pt-3 pb-6">
      <div className="text-[12.5px] text-shell-text-tertiary mb-1">{apps.length} {apps.length === 1 ? "result" : "results"} in {title}</div>
      <AppRowList apps={apps} onInstall={onInstall} installTargets={installTargets} runtimeHosts={runtimeHosts} />
    </div>
  );
}

/* ------------------------------------------------------------------
   SearchView
   ------------------------------------------------------------------ */

export function SearchView({ search, results, onInstall, installTargets, runtimeHosts = {} }: {
  search: string; results: CatalogApp[]; onInstall: (id: string) => void; installTargets: InstallTarget[];
  runtimeHosts?: Record<string, string | null>;
}) {
  const q = search.trim();
  if (!q) {
    return (
      <div className="flex flex-col items-center justify-center gap-2.5 px-8 py-24 text-center">
        <Search className="w-9 h-9 text-shell-text-tertiary" />
        <p className="text-[15px] text-shell-text-secondary">Find apps, agents, models and more</p>
      </div>
    );
  }
  if (results.length === 0) {
    return (
      <div className="flex flex-col items-center justify-center gap-2.5 px-8 py-24 text-center">
        <Package className="w-9 h-9 text-shell-text-tertiary" />
        <p className="text-[15px] text-shell-text-secondary">No results for &ldquo;{q}&rdquo;</p>
      </div>
    );
  }
  return (
    <div className="px-4 pt-3 pb-6">
      <div className="text-[12.5px] text-shell-text-tertiary mb-1">{results.length} {results.length === 1 ? "result" : "results"}</div>
      <AppRowList apps={results} onInstall={onInstall} installTargets={installTargets} runtimeHosts={runtimeHosts} />
    </div>
  );
}

/* ------------------------------------------------------------------
   DeviceSheet - bottom sheet replacing the desktop device pill bar
   ------------------------------------------------------------------ */

export function DeviceSheet({
  installTargets, selected, onChange, onClose,
}: {
  installTargets: InstallTarget[];
  selected: string[];
  onChange: (next: string[]) => void;
  onClose: () => void;
}) {
  const selSet = new Set(selected);
  const toggle = (name: string) => {
    onChange(selSet.has(name) ? selected.filter((n) => n !== name) : [...selected, name]);
  };
  return (
    <div className="absolute inset-0 z-50 flex flex-col justify-end" role="dialog" aria-modal="true" aria-label="Filter by device">
      <button type="button" aria-label="Close" onClick={onClose} className="absolute inset-0 bg-black/50" />
      <div
        className="relative rounded-t-3xl border-t border-shell-border-strong bg-shell-bg-deep px-4 pt-3 pb-5"
        style={{ paddingBottom: "calc(env(safe-area-inset-bottom, 0px) + 20px)" }}
      >
        <div className="mx-auto mb-3 h-1 w-9 rounded-full bg-shell-surface-active" aria-hidden />
        <div className="flex items-center justify-between mb-3">
          <h3 className="text-[17px] font-bold text-shell-text">Filter by device</h3>
          {selected.length > 0 && (
            <button type="button" onClick={() => onChange([])} className="text-[13px] font-medium active:opacity-60" style={{ color: "var(--color-accent-strong)" }}>
              Clear
            </button>
          )}
        </div>
        <div className="flex flex-col gap-1">
          {installTargets.map((d) => {
            const on = selSet.has(d.name);
            return (
              <button
                key={d.name}
                type="button"
                onClick={() => toggle(d.name)}
                aria-pressed={on}
                className="flex items-center gap-3 px-3 py-3 rounded-xl active:bg-shell-surface transition-colors"
                style={{ background: on ? "var(--color-accent-soft)" : "transparent" }}
              >
                <Cpu className="w-4 h-4 shrink-0" style={{ color: on ? "var(--color-accent-strong)" : "var(--color-shell-text-tertiary)" }} />
                <span className="flex-1 text-left text-[15px] text-shell-text truncate"><MachineLabel row={d} fallback={d.friendly_name ?? d.label} /></span>
                {d.tier_id && d.hardware_known !== false && (
                  <span className="text-[11px] uppercase tracking-wide text-shell-text-tertiary">{d.tier_id.replace(/^arm-|^x86-|^apple-/, "")}</span>
                )}
                {on && <Check className="w-4 h-4 shrink-0" style={{ color: "var(--color-accent-strong)" }} />}
              </button>
            );
          })}
        </div>
        <button
          type="button"
          onClick={onClose}
          className="mt-4 w-full h-11 rounded-xl bg-shell-surface-active text-shell-text text-[15px] font-semibold active:scale-[0.98] transition-transform inline-flex items-center justify-center gap-2"
        >
          <ArrowDownToLine className="w-4 h-4" /> Done
        </button>
      </div>
    </div>
  );
}
