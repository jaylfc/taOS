import * as LucideIcons from "lucide-react";
import { Package } from "lucide-react";
import type { OptionalAppCatalogEntry } from "./updates-types";

// Render a lucide icon by kebab-case name (matches the format used in optional-apps registry).
function AppIconGlyph({ iconName, size = 16 }: { iconName: string; size?: number }) {
  const pascal = iconName
    .split("-")
    .map((s) => s.charAt(0).toUpperCase() + s.slice(1))
    .join("");
  const Glyph = (LucideIcons[pascal as keyof typeof LucideIcons] as LucideIcons.LucideIcon) ?? Package;
  return <Glyph size={size} />;
}

// A single optional app row in the Updates panel. Keyed by `source` so a
// future "package" source can add its own Update button without touching this
// component layout.
export function OptionalAppRow({
  entry,
  displayName,
  iconName,
  onScrollToSystem,
}: {
  entry: OptionalAppCatalogEntry;
  displayName: string;
  iconName: string;
  onScrollToSystem: () => void;
}) {
  return (
    <div className="flex items-center gap-3 py-2.5">
      <div className="w-8 h-8 rounded-lg bg-shell-surface-active flex items-center justify-center shrink-0 text-shell-text-secondary">
        <AppIconGlyph iconName={iconName} size={15} />
      </div>
      <div className="flex-1 min-w-0">
        <div className="flex items-center gap-2 flex-wrap">
          <span className="text-sm font-medium text-shell-text truncate">{displayName}</span>
          <span className="font-mono text-[10px] text-shell-text-tertiary">{entry.version}</span>
          {entry.source === "core" && (
            <span className="text-[9px] font-semibold uppercase tracking-wider px-1.5 py-0.5 rounded bg-shell-surface-active text-shell-text-tertiary border border-shell-border-strong">
              Core
            </span>
          )}
        </div>
        {entry.source === "core" && entry.update_available ? (
          <div className="flex items-center gap-1.5 mt-0.5">
            <span className="text-[11px] text-amber-300/80">
              Update available, included in the next system update
            </span>
            <button
              type="button"
              onClick={onScrollToSystem}
              className="text-[11px] text-accent underline underline-offset-2 hover:text-shell-text-secondary transition-colors"
              aria-label="Scroll to system update"
            >
              Install now
            </button>
          </div>
        ) : (
          <span className="text-[11px] text-shell-text-tertiary mt-0.5">Up to date</span>
        )}
      </div>
    </div>
  );
}
