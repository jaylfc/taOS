import { useState, useMemo, useRef } from "react";
import { Search, X } from "lucide-react";
import { getLaunchableApps, getApp, getOrRegisterServiceApp } from "@/registry/app-registry";
import { useProcessStore } from "@/stores/process-store";
import { useShortcut } from "@/hooks/use-shortcut-registry";
import { LaunchpadIcon } from "./LaunchpadIcon";
import { ServiceIcon } from "./ServiceIcon";
import { useInstalledServices } from "@/hooks/use-installed-services";
import { useInstalledOptionalApps } from "@/hooks/use-installed-optional-apps";
import { useInstalledUserspaceApps } from "@/hooks/use-installed-userspace-apps";

interface Props {
  open: boolean;
  onClose: () => void;
  onOpenApp?: (windowId: string) => void;
  /** Mobile layout only: the top bar and dock heights, so the overlay sits
   *  between them instead of covering the top bar and stopping short of the dock. */
  insets?: { top: string; bottom: string };
}

const CATEGORY_LABELS: Record<string, string> = {
  platform: "Platform",
  studio: "Studio",
  os: "Utilities",
  streaming: "Streaming Apps",
  game: "Games",
};

export function Launchpad({ open, onClose, onOpenApp, insets }: Props) {
  const [query, setQuery] = useState("");
  const openRef = useRef(open);
  openRef.current = open;
  const { openWindow } = useProcessStore();
  const installedServices = useInstalledServices();
  const installedOptional = useInstalledOptionalApps();
  const installedUserspace = useInstalledUserspaceApps();

  // Register Escape at overlay priority so it beats any system shortcuts when open
  useShortcut("Escape", () => { if (openRef.current) onClose(); }, "Close launchpad", "overlay");
  // Detect mobile to skip autoFocus (prevents iOS keyboard popping automatically)
  const isMobile = typeof window !== "undefined" && window.innerWidth < 640;
  // Phone widths match the home screen grid (MobileHomePages: 4 columns).
  const gridColumns = isMobile ? "repeat(4, minmax(0, 1fr))" : "repeat(auto-fill, minmax(100px, 1fr))";

  const apps = useMemo(() => {
    // Installed services and userspace apps render in their own sections below.
    // Exclude dynamically-registered service:* and userspace:* entries from the
    // registry grouping so they don't also appear under a built-in category.
    const all = getLaunchableApps(installedOptional).filter(
      (a) => !a.id.startsWith("service:") && !a.id.startsWith("userspace:"),
    );
    if (!query.trim()) return all;
    const q = query.toLowerCase();
    return all.filter((a) => a.name.toLowerCase().includes(q));
  }, [query, installedOptional]);

  const grouped = useMemo(() => {
    const groups: Record<string, typeof apps> = {};
    for (const app of apps) {
      (groups[app.category] ??= []).push(app);
    }
    return groups;
  }, [apps]);

  const handleLaunch = (appId: string) => {
    const app = getApp(appId);
    if (app) {
      const wid = openWindow(appId, app.defaultSize, undefined, { location: app.location });
      onOpenApp?.(wid);
    }
    onClose();
    setQuery("");
  };

  const handleLaunchService = (appId: string, displayName: string, url: string) => {
    const manifest = getOrRegisterServiceApp(appId, displayName);
    const wid = openWindow(manifest.id, manifest.defaultSize, { url, displayName });
    onOpenApp?.(wid);
    onClose();
    setQuery("");
  };

  // Filter services by search query if one is active
  const filteredServices = useMemo(() => {
    if (!query.trim()) return installedServices;
    const q = query.toLowerCase();
    return installedServices.filter((s) => s.display_name.toLowerCase().includes(q));
  }, [installedServices, query]);

  // Filter userspace apps by search query if one is active
  const filteredUserspace = useMemo(() => {
    if (!query.trim()) return installedUserspace;
    const q = query.toLowerCase();
    return installedUserspace.filter((a) => a.name.toLowerCase().includes(q));
  }, [installedUserspace, query]);

  if (!open) return null;

  return (
    <div
      role="dialog"
      aria-modal="true"
      aria-label="Launchpad"
      className="fixed top-0 left-0 right-0 z-[9000] flex flex-col backdrop-blur-md bg-black/40"
      onClick={onClose}
      style={insets ? {
        top: insets.top,
        bottom: insets.bottom,
        paddingTop: 16,
      } : {
        bottom: isMobile ? 76 : 0,
        paddingTop: "calc(env(safe-area-inset-top, 0px) + 60px)",
        paddingBottom: isMobile ? 16 : "calc(52px + env(safe-area-inset-bottom, 0px) + 16px)",
      }}
    >
      {/* Wide outer container: ~90vw, capped at 1600px so ultrawide stays sane.
          On mobile it takes the full width like the home screen does. */}
      <div
        className={`w-full mx-auto flex-1 flex flex-col min-h-0 ${insets ? "px-4" : "px-6 sm:px-10"}`}
        style={{ maxWidth: insets ? undefined : "min(90vw, 1600px)" }}
      >
        {/* Search bar: stays a comfortable narrower width, centered */}
        <div
          className="flex items-center gap-2 px-4 py-2 mb-6 rounded-xl bg-white/10 border border-white/10 shrink-0 mx-auto w-full"
          style={{ maxWidth: "min(600px, 100%)" }}
          onClick={(e) => e.stopPropagation()}
        >
          <Search size={16} className="text-shell-text-tertiary" />
          <input
            type="text"
            value={query}
            onChange={(e) => setQuery(e.target.value)}
            placeholder="Search apps..."
            className="flex-1 bg-transparent text-sm text-shell-text outline-none placeholder:text-shell-text-tertiary"
            autoFocus={!isMobile}
            aria-label="Search apps"
          />
          {query && (
            <button onClick={() => setQuery("")} aria-label="Clear search">
              <X size={14} className="text-shell-text-tertiary" />
            </button>
          )}
        </div>

        {/* Touch scrolls without a scrollbar; a classic one steals gutter width
            and pushes the grid off centre. */}
        <div
          className={`flex-1 overflow-y-auto space-y-8 ${insets
            ? "pb-4 [scrollbar-width:none] [-ms-overflow-style:none] [&::-webkit-scrollbar]:hidden"
            : "pr-1"}`}
        >
          {Object.entries(grouped).map(([category, categoryApps]) => (
            <div key={category}>
              <h3 className="text-xs font-medium text-shell-text-tertiary uppercase tracking-wide mb-4 px-1">
                {CATEGORY_LABELS[category] ?? category}
              </h3>
              {/* Responsive grid: auto-fill columns, each icon cell min 100px wide */}
              <div className="grid gap-2 sm:gap-3" style={{ gridTemplateColumns: gridColumns }}>
                {categoryApps.map((app) => (
                  <LaunchpadIcon key={app.id} app={app} onClick={() => handleLaunch(app.id)} />
                ))}
              </div>
            </div>
          ))}

          {filteredUserspace.length > 0 && (
            <div>
              <h3 className="text-xs font-medium text-shell-text-tertiary uppercase tracking-wide mb-4 px-1">
                My Apps
              </h3>
              <div className="grid gap-2 sm:gap-3" style={{ gridTemplateColumns: gridColumns }}>
                {filteredUserspace.map((app) => (
                  <LaunchpadIcon key={app.id} app={app} onClick={() => handleLaunch(app.id)} />
                ))}
              </div>
            </div>
          )}

          {filteredServices.length > 0 && (
            <div>
              <h3 className="text-xs font-medium text-shell-text-tertiary uppercase tracking-wide mb-4 px-1">
                Services
              </h3>
              <div className="grid gap-2 sm:gap-3" style={{ gridTemplateColumns: gridColumns }}>
                {filteredServices.map((svc) => (
                  <ServiceIcon
                    key={svc.app_id}
                    service={svc}
                    onClick={() => handleLaunchService(svc.app_id, svc.display_name, svc.url)}
                  />
                ))}
              </div>
            </div>
          )}
        </div>
      </div>
    </div>
  );
}
