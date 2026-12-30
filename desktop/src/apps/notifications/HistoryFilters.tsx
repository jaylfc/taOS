import type { RangeKey, StateKey } from "./history-utils";
import { Segmented } from "@/components/look";
import { cn } from "@/lib/utils";
import { LEVELS, RANGES, STATES, sourceName, toggle } from "./history-utils";

const LEGEND = "mb-1.5 text-xs font-medium text-shell-text/70";
const DATE = "h-9 rounded-full bg-shell-surface-active px-3 text-[13px] text-shell-text outline-none focus-visible:ring-2 focus-visible:ring-accent max-md:h-11 max-md:text-base";

/** A choice that can be on together with others. */
function Chip({ label, name, checked, onChange }: { label: string; name: string; checked: boolean; onChange: () => void }) {
  return (
    <label
      className={cn(
        "relative inline-flex h-8 cursor-pointer items-center rounded-full px-3 text-[13px] font-medium max-md:h-11 max-md:px-4",
        "focus-within:ring-2 focus-within:ring-accent",
        checked ? "bg-accent text-on-accent" : "bg-shell-surface-active text-shell-text hover:bg-shell-surface-hover",
      )}
    >
      <input type="checkbox" checked={checked} onChange={onChange} aria-label={name} className="absolute inset-0 cursor-pointer opacity-0" />
      {label}
    </label>
  );
}

export function HistoryFilters({
  idPrefix,
  availableSources,
  sources,
  setSources,
  levels,
  setLevels,
  range,
  setRange,
  customFrom,
  setCustomFrom,
  customTo,
  setCustomTo,
  stateFilter,
  setStateFilter,
}: {
  idPrefix: string;
  availableSources: string[];
  sources: string[];
  setSources: (v: string[] | ((p: string[]) => string[])) => void;
  levels: string[];
  setLevels: (v: string[] | ((p: string[]) => string[])) => void;
  range: RangeKey;
  setRange: (v: RangeKey) => void;
  customFrom: string;
  setCustomFrom: (v: string) => void;
  customTo: string;
  setCustomTo: (v: string) => void;
  stateFilter: StateKey;
  setStateFilter: (v: StateKey) => void;
}) {
  return (
    <div role="group" aria-label="Notification history filters" className="flex flex-wrap gap-x-6 gap-y-3">
      <fieldset className="min-w-0">
        <legend className={LEGEND}>State</legend>
        <Segmented label="State" options={STATES.map((s) => ({ id: s.key, label: s.label }))} value={stateFilter} onPick={setStateFilter} />
      </fieldset>

      <fieldset className="min-w-0">
        <legend className={LEGEND}>Date</legend>
        <div className="flex flex-wrap items-center gap-2">
          <select value={range} onChange={(e) => setRange(e.target.value as RangeKey)} aria-label="Date range" className={DATE}>
            {RANGES.map((r) => (
              <option key={r.key} value={r.key}>{r.label}</option>
            ))}
          </select>
          {range === "custom" && (
            <>
              <label htmlFor={`${idPrefix}-from`} className="text-[13px] text-shell-text/70">From</label>
              <input id={`${idPrefix}-from`} type="date" value={customFrom} onChange={(e) => setCustomFrom(e.target.value)} className={DATE} />
              <label htmlFor={`${idPrefix}-to`} className="text-[13px] text-shell-text/70">To</label>
              <input id={`${idPrefix}-to`} type="date" value={customTo} onChange={(e) => setCustomTo(e.target.value)} className={DATE} />
            </>
          )}
        </div>
      </fieldset>

      <fieldset className="min-w-0">
        <legend className={LEGEND}>Level</legend>
        <div className="flex flex-wrap gap-1.5">
          {LEVELS.map((l) => (
            <Chip key={l} label={l} name={`Level ${l}`} checked={levels.includes(l)} onChange={() => setLevels((prev) => toggle(prev, l))} />
          ))}
        </div>
      </fieldset>

      {availableSources.length > 0 && (
        <fieldset className="min-w-0">
          <legend className={LEGEND}>Source</legend>
          <div className="flex max-h-28 flex-wrap gap-1.5 overflow-y-auto p-0.5">
            {availableSources.map((s) => (
              <Chip key={s} label={sourceName(s)} name={`Source ${s}`} checked={sources.includes(s)} onChange={() => setSources((prev) => toggle(prev, s))} />
            ))}
          </div>
        </fieldset>
      )}
    </div>
  );
}
