import { useState, useMemo, useCallback, useEffect, useRef } from "react";
import { Search, Package, Loader2, RefreshCw, Cpu, X } from "lucide-react";
import type { CatalogApp, InstallTarget } from "./types";
import type { ResolveResponse } from "./resolver-types";
import { filterCatalog, compatFromResolver } from "./filter";
import { machineName, useComputers } from "@/lib/machines";
import { AppRowList, FeatureCard, Carousel, SectionHead } from "./mobile-cards";
import { TabBar, type MobileTab } from "./mobile-tabs";
import { SectionView, SearchView, DeviceSheet } from "./mobile-views";

/* ------------------------------------------------------------------
   Mobile Store - Apple App Store-style presentation.

   Switched on from index.tsx via useIsMobile(). The desktop render
   path is untouched. All catalog data, install logic, device/backend
   filtering and resolver state are owned by StoreApp and passed in;
   this file only restructures the PRESENTATION for a phone.

   Icons resolve through the shared AppIcon component (logo with a
   branded-monogram fallback), so no app tile ever shows up blank.
   ------------------------------------------------------------------ */

/* ------------------------------------------------------------------
   MobileStore
   ------------------------------------------------------------------ */

const NAV_TYPE_MAP: Record<string, string[]> = {
  apps: ["streaming-app", "ai-app", "productivity", "home", "monitoring", "automation", "image-gen", "voice", "video-gen", "plugin"],
  agents: ["agent-framework"],
  updates: [],
};

interface Props {
  apps: CatalogApp[];
  loading: boolean;
  installTargets: InstallTarget[];
  selectedDevices: string[];
  onDevicesChange: (next: string[]) => void;
  selectedBackends: string[];
  compatMap: Map<string, ResolveResponse>;
  onInstall: (id: string) => void;
  /** Recorded runtime host per installed app id; optional for other renderers. */
  runtimeHosts?: Record<string, string | null>;
}

export function MobileStore({
  apps, loading, installTargets, selectedDevices, onDevicesChange,
  selectedBackends, compatMap, onInstall, runtimeHosts = {},
}: Props) {
  const [tab, setTab] = useState<MobileTab>("discover");
  const [search, setSearch] = useState("");
  const [deviceSheet, setDeviceSheet] = useState(false);
  const scrollRef = useRef<HTMLDivElement>(null);
  const searchInputRef = useRef<HTMLInputElement>(null);

  // Reset scroll to top whenever the section changes.
  useEffect(() => { scrollRef.current?.scrollTo({ top: 0 }); }, [tab]);

  // Focus the search field when the Search tab opens.
  useEffect(() => {
    if (tab === "search") {
      const id = window.setTimeout(() => searchInputRef.current?.focus(), 60);
      return () => window.clearTimeout(id);
    }
  }, [tab]);

  /* Device-aware compatible list for the current tab, reusing the same
     helpers the desktop grid uses so device/backend filters and the model
     resolver still gate what shows. */
  const compatibleFor = useCallback((pool: CatalogApp[]): CatalogApp[] => {
    const selDevObjs = installTargets.filter((t) => selectedDevices.includes(t.name));
    const { compatible } = filterCatalog(pool, selDevObjs, selectedBackends);
    return compatible.filter((a) =>
      a.type !== "model" || compatFromResolver(a.id, compatMap, false),
    );
  }, [installTargets, selectedDevices, selectedBackends, compatMap]);

  const tabPool = useMemo(() => {
    const types = NAV_TYPE_MAP[tab] ?? [];
    if (tab === "updates") return apps.filter((a) => a.installed && a.update_available === true);
    if (types.length === 0) return apps;
    return apps.filter((a) => types.includes(a.type) || types.includes(a.category ?? ""));
  }, [apps, tab]);

  const tabApps = useMemo(() => compatibleFor(tabPool), [compatibleFor, tabPool]);

  const searchResults = useMemo(() => {
    const q = search.trim().toLowerCase();
    if (!q) return [];
    return compatibleFor(
      apps.filter((a) => a.name.toLowerCase().includes(q) || a.description.toLowerCase().includes(q)),
    );
  }, [apps, search, compatibleFor]);

  /* Discover sections, mirroring the desktop curation. */
  const discoverApps = useMemo(() => compatibleFor(apps), [compatibleFor, apps]);
  const hero = useMemo(
    () => discoverApps.find((a) => a.id === "comfyui") ?? discoverApps.find((a) => a.cover) ?? discoverApps[0],
    [discoverApps],
  );
  const popular = useMemo(
    () => [...discoverApps].filter((a) => (a.stars ?? 0) > 0).sort((a, b) => (b.stars ?? 0) - (a.stars ?? 0)).slice(0, 8),
    [discoverApps],
  );
  const subscriptions = useMemo(() => {
    const ids = ["sonarr", "radarr", "qbittorrent", "sabnzbd", "homebridge", "adguard-home", "uptime-kuma", "nextcloud"];
    return ids.map((id) => discoverApps.find((a) => a.id === id)).filter(Boolean).slice(0, 6) as CatalogApp[];
  }, [discoverApps]);
  const frameworks = useMemo(
    () => discoverApps.filter((a) => a.type === "agent-framework" || a.category === "agent-framework").slice(0, 6),
    [discoverApps],
  );

  // Header title per section.
  const headerTitle =
    tab === "discover" ? "Discover" :
    tab === "apps" ? "Apps" :
    tab === "agents" ? "Agents" :
    tab === "search" ? "Search" : "Updates";

  const computers = useComputers();
  const selectedDeviceLabel = useMemo(() => {
    if (selectedDevices.length === 0) return "All devices";
    if (selectedDevices.length === 1) {
      const d = installTargets.find((t) => t.name === selectedDevices[0]);
      return d ? machineName(d, computers, d.friendly_name ?? d.label) : "1 device";
    }
    return `${selectedDevices.length} devices`;
  }, [selectedDevices, installTargets, computers]);

  const goSearch = useCallback(() => setTab("search"), []);

  return (
    <div className="flex flex-col h-full bg-shell-bg" style={{ overscrollBehavior: "contain" }}>
      {/* Sticky header */}
      <header className="shrink-0 px-4 pt-3 pb-2.5 border-b border-shell-border bg-shell-bg/95" style={{ backdropFilter: "blur(12px)", WebkitBackdropFilter: "blur(12px)" }}>
        <div className="flex items-center justify-between gap-3">
          <h1 className="text-[26px] font-extrabold text-shell-text tracking-[-0.02em] leading-none truncate">{headerTitle}</h1>
          <div className="flex items-center gap-2 shrink-0">
            {/* Device chip - folds the device pill bar into the header */}
            {installTargets.length > 1 && (
              <button
                type="button"
                onClick={() => setDeviceSheet(true)}
                className="inline-flex items-center gap-1.5 h-8 pl-2.5 pr-3 rounded-full border border-shell-border bg-shell-surface text-[12.5px] text-shell-text-secondary active:opacity-60 transition-opacity max-w-[150px]"
                aria-label={`Filter by device. Current: ${selectedDeviceLabel}`}
              >
                <Cpu className="w-3.5 h-3.5 shrink-0" style={{ color: "var(--color-accent)" }} />
                <span className="truncate">{selectedDeviceLabel}</span>
              </button>
            )}
            {tab !== "search" && (
              <button
                type="button"
                onClick={goSearch}
                aria-label="Search the store"
                className="flex items-center justify-center w-8 h-8 rounded-full border border-shell-border bg-shell-surface active:opacity-60 transition-opacity"
              >
                <Search className="w-4 h-4 text-shell-text-secondary" />
              </button>
            )}
          </div>
        </div>
        {tab === "search" && (
          <div className="relative mt-2.5">
            <Search className="absolute left-3 top-1/2 -translate-y-1/2 w-4 h-4 text-shell-text-tertiary pointer-events-none" />
            <input
              ref={searchInputRef}
              type="text"
              inputMode="search"
              value={search}
              onChange={(e) => setSearch(e.target.value)}
              placeholder="Apps, agents, models, MCP servers"
              aria-label="Search the store"
              className="w-full h-10 pl-9 pr-9 rounded-xl bg-shell-surface border border-shell-border text-[15px] text-shell-text placeholder:text-shell-text-tertiary focus-visible:outline-none focus-visible:border-shell-border-strong"
            />
            {search && (
              <button
                type="button"
                onClick={() => setSearch("")}
                aria-label="Clear search"
                className="absolute right-2.5 top-1/2 -translate-y-1/2 w-6 h-6 flex items-center justify-center rounded-full bg-shell-surface-active active:opacity-60"
              >
                <X className="w-3.5 h-3.5 text-shell-text-secondary" />
              </button>
            )}
          </div>
        )}
      </header>

      {/* Scrolling feed */}
      <div ref={scrollRef} className="flex-1 overflow-y-auto" style={{ WebkitOverflowScrolling: "touch" }}>
        {loading ? (
          <div className="flex items-center justify-center py-20">
            <Loader2 className="w-6 h-6 text-shell-text-tertiary animate-spin" />
          </div>
        ) : tab === "search" ? (
          <SearchView search={search} results={searchResults} onInstall={onInstall} installTargets={installTargets} runtimeHosts={runtimeHosts} />
        ) : tab === "discover" ? (
          <div className="flex flex-col gap-7 pt-4 pb-6">
            {hero && (
              <div className="px-4">
                <FeatureCard app={hero} onInstall={onInstall} installTargets={installTargets} hero runtimeHost={runtimeHosts[hero.id] ?? null} />
              </div>
            )}
            {popular.length > 0 && (
              <section>
                <SectionHead sub="This week" title="Popular now" onSeeAll={() => setTab("apps")} />
                <Carousel>
                  {popular.map((app) => (
                    <FeatureCard key={app.id} app={app} onInstall={onInstall} installTargets={installTargets} runtimeHost={runtimeHosts[app.id] ?? null} />
                  ))}
                </Carousel>
              </section>
            )}
            {subscriptions.length > 0 && (
              <section className="px-4">
                <SectionHead sub="Self-hosted" title="Replace your subscriptions" />
                <AppRowList apps={subscriptions} onInstall={onInstall} installTargets={installTargets} runtimeHosts={runtimeHosts} />
              </section>
            )}
            {frameworks.length > 0 && (
              <section className="px-4">
                <SectionHead sub="Frameworks" title="Build agents with" onSeeAll={() => setTab("agents")} />
                <AppRowList apps={frameworks} onInstall={onInstall} installTargets={installTargets} runtimeHosts={runtimeHosts} />
              </section>
            )}
          </div>
        ) : (
          <SectionView
            title={headerTitle}
            apps={tabApps}
            onInstall={onInstall}
            installTargets={installTargets}
            empty={
              tab === "updates"
                ? { icon: <RefreshCw className="w-9 h-9" />, line: "You're all up to date" }
                : { icon: <Package className="w-9 h-9" />, line: "Nothing here yet" }
            }
            onBrowse={() => setTab("discover")}
            runtimeHosts={runtimeHosts}
          />
        )}
      </div>

      {/* Bottom tab bar */}
      <TabBar active={tab} onSelect={setTab} />

      {/* Device filter sheet */}
      {deviceSheet && (
        <DeviceSheet
          installTargets={installTargets}
          selected={selectedDevices}
          onChange={onDevicesChange}
          onClose={() => setDeviceSheet(false)}
        />
      )}
    </div>
  );
}

export default MobileStore;
