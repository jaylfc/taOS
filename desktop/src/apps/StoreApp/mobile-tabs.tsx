import { Search, Compass, Grid2x2, Bot, RefreshCw } from "lucide-react";

/* ------------------------------------------------------------------
   Tab bar
   ------------------------------------------------------------------ */

export type MobileTab = "discover" | "apps" | "agents" | "search" | "updates";

const TABS: { id: MobileTab; label: string; icon: React.ReactNode }[] = [
  { id: "discover", label: "Discover", icon: <Compass size={22} /> },
  { id: "apps",     label: "Apps",     icon: <Grid2x2 size={22} /> },
  { id: "agents",   label: "Agents",   icon: <Bot size={22} /> },
  { id: "search",   label: "Search",   icon: <Search size={22} /> },
  { id: "updates",  label: "Updates",  icon: <RefreshCw size={22} /> },
];

export function TabBar({ active, onSelect }: { active: MobileTab; onSelect: (t: MobileTab) => void }) {
  return (
    <nav
      className="shrink-0 flex items-stretch border-t"
      style={{
        backgroundColor: "var(--color-dock-bg)",
        borderColor: "var(--color-dock-border)",
        backdropFilter: "blur(20px)",
        WebkitBackdropFilter: "blur(20px)",
        paddingBottom: "env(safe-area-inset-bottom, 0px)",
      }}
      aria-label="Store sections"
    >
      {TABS.map((t) => {
        const on = active === t.id;
        return (
          <button
            key={t.id}
            type="button"
            onClick={() => onSelect(t.id)}
            aria-current={on ? "page" : undefined}
            className="flex-1 flex flex-col items-center justify-center gap-0.5 pt-2 pb-1.5 active:opacity-60 transition-opacity"
            style={{ color: on ? "var(--color-accent-strong)" : "var(--color-shell-text-tertiary)" }}
          >
            {t.icon}
            <span className="text-[10px] font-medium tracking-tight">{t.label}</span>
          </button>
        );
      })}
    </nav>
  );
}
