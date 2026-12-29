import { cn } from "@/lib/utils";

interface Core { core: number; load_percent: number; freq_khz?: number }

export const coreWords = (c: Core) =>
  `core ${c.core}: ${Math.round(c.load_percent)} %${c.freq_khz ? `, ${(c.freq_khz / 1e6).toFixed(1)} GHz` : ""}`;

/** The cores side by side. The same figures are in words under "show more". */
export function CoreBars({ cores, label }: { cores: Core[]; label: string }) {
  if (!cores.length) return null;
  return (
    <ul
      aria-label={label}
      className={cn("m-0 hidden h-[46px] max-w-[190px] list-none items-stretch p-0 @3xl:flex", cores.length > 16 ? "gap-px" : "gap-[3px]")}
    >
      {cores.map((c) => (
        <li
          key={c.core}
          aria-label={coreWords(c)}
          title={coreWords(c)}
          className="flex w-[11px] min-w-[2px] shrink items-end overflow-hidden rounded bg-shell-surface-active"
        >
          <span
            className={cn("w-full rounded", c.load_percent < 80 ? "bg-(--color-shell-hue-blue)" : c.load_percent < 95 ? "bg-(--color-shell-hue-yellow)" : "bg-(--color-shell-danger)")}
            style={{ height: `${Math.min(100, Math.max(0, c.load_percent))}%` }}
          />
        </li>
      ))}
    </ul>
  );
}
