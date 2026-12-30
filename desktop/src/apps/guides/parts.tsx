import { ChevronDown, Cpu, Sparkles } from "lucide-react";
import { SideItem, useMenu } from "@/components/look";
import { copyText } from "@/lib/clipboard";

export interface Tier {
  label: string;
  description: string;
  icon: string;
}

export interface UseCase {
  label: string;
  description: string;
  icon: string;
}

export interface Recommendation {
  model: string;
  reason: string;
  note?: string;
}

export interface RecommendationsResponse {
  hardware: string;
  use_case: string;
  recommendations: Recommendation[];
}

export function GuidelineBanner() {
  return (
    <div className="rounded-[20px] bg-shell-surface px-4 py-3 text-sm text-shell-text/70">
      <span>
        These are our own recommendations. The Store shows what can run on your
        hardware, Guides show what runs well.
      </span>
    </div>
  );
}

export function RecRow({ rec }: { rec: Recommendation }) {
  const menu = useMenu(() => [
    { label: "Copy model name", action: () => void copyText(rec.model) },
  ]);
  return (
    <div {...menu.bind} className="flex flex-col gap-1.5">
      {menu.node}
      <div className="flex items-center gap-2">
        <Sparkles size={16} className="shrink-0 text-shell-hue-yellow" />
        <span className="text-base font-semibold text-shell-text">{rec.model}</span>
      </div>
      <p className="text-sm text-shell-text/70">
        <span className="font-medium text-shell-text">Why: </span>
        {rec.reason}
      </p>
      {rec.note && (
        <p className="text-xs italic text-shell-text/60">{rec.note}</p>
      )}
    </div>
  );
}

export function TierEntry({
  tierKey,
  tier,
  selected,
  onSelect,
}: {
  tierKey: string;
  tier: { label: string; description: string };
  selected: boolean;
  onSelect: (key: string) => void;
}) {
  const menu = useMenu(() => [{ label: "Select", action: () => onSelect(tierKey) }]);
  return (
    <>
      <div {...menu.bind}>
        <SideItem icon={Cpu} label={tier.label} selected={selected} onClick={() => onSelect(tierKey)} />
      </div>
      {menu.node}
    </>
  );
}

export function StyledSelect({
  value,
  onChange,
  options,
  placeholder,
}: {
  value: string;
  onChange: (v: string) => void;
  options: { key: string; label: string; description: string }[];
  placeholder: string;
}) {
  return (
    <div className="relative w-full max-w-xs max-md:max-w-none">
      <select
        value={value}
        onChange={(e) => onChange(e.target.value)}
        className="w-full truncate appearance-none rounded-full bg-shell-surface-active px-3 py-2.5 pr-8 text-sm text-shell-text focus:outline-none focus:ring-2 focus:ring-accent max-md:min-h-11"
      >
        <option value="" disabled>
          {placeholder}
        </option>
        {options.map((opt) => (
          <option key={opt.key} value={opt.key}>
            {opt.label} — {opt.description}
          </option>
        ))}
      </select>
      <ChevronDown
        size={14}
        className="pointer-events-none absolute right-3 top-1/2 -translate-y-1/2 text-shell-text/70"
      />
    </div>
  );
}
