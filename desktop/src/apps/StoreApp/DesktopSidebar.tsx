import { Search, Cpu } from "lucide-react";
import { Input } from "@/components/ui";
import { NAV, type NavId } from "./nav";

export function DesktopSidebar({ search, setSearch, activeNav, setActiveNav, profileLabel, profileSub }: {
  search: string;
  setSearch: (s: string) => void;
  activeNav: NavId;
  setActiveNav: (n: NavId) => void;
  profileLabel: string;
  profileSub: string;
}) {
  return (
    <aside className="w-52 shrink-0 bg-shell-bg-deep border-r border-shell-border flex flex-col overflow-y-auto">
      <div className="px-3 pt-4 pb-2">
        {/* Inline search */}
        <div className="relative">
          <Search className="absolute left-2.5 top-1/2 -translate-y-1/2 w-3.5 h-3.5 text-shell-text-tertiary pointer-events-none" />
          <Input
            type="text"
            placeholder="Search apps, agents..."
            value={search}
            onChange={(e) => setSearch(e.target.value)}
            className="pl-8 h-8 text-xs"
            aria-label="Search apps"
          />
        </div>
      </div>
      <nav className="flex-1 py-1 px-2">
        {(() => {
          let lastGroup: string | undefined = undefined;
          return NAV.map((item) => {
            const showGroupHeader = item.group && item.group !== lastGroup;
            lastGroup = item.group;
            return (
              <div key={item.id}>
                {showGroupHeader && (
                  <div className="px-3 pt-4 pb-1 text-[10.5px] font-semibold uppercase tracking-widest text-shell-text-tertiary">
                    {item.group}
                  </div>
                )}
                <button
                  type="button"
                  onClick={() => setActiveNav(item.id)}
                  className={`w-full flex items-center gap-2.5 px-3 py-2 rounded-lg text-[13px] transition-colors ${activeNav === item.id ? "bg-shell-surface-active text-shell-text font-medium" : "text-shell-text-secondary hover:text-shell-text hover:bg-shell-surface"}`}
                  aria-current={activeNav === item.id ? "page" : undefined}
                >
                  <span className={`shrink-0 ${activeNav === item.id ? "text-accent" : ""}`}>{item.icon}</span>
                  {item.label}
                </button>
              </div>
            );
          });
        })()}
      </nav>
      {/* Hardware profile pill */}
      <div className="m-3 p-3 rounded-xl bg-shell-surface border border-shell-border">
        <div className="flex items-center gap-1.5 mb-0.5">
          <Cpu className="w-3 h-3 text-accent shrink-0" />
          <span className="text-[12px] font-semibold text-shell-text truncate">{profileLabel}</span>
        </div>
        <div className="text-[11px] text-shell-text-tertiary capitalize">{profileSub}</div>
      </div>
    </aside>
  );
}
