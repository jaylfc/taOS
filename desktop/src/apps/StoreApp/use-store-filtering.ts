import { useEffect, useMemo } from "react";
import type { CatalogApp, InstallTarget } from "./types";
import type { ResolveResponse } from "./resolver-types";
import { filterCatalog, compatFromResolver } from "./filter";
import type { NavId } from "./nav";

/** What the chosen section, search, machines and backends leave of the catalogue. */
export function useStoreFiltering({ apps, search, activeNav, installTargets, selectedDevices, selectedBackends, setSelectedBackends, compatMap }: {
  apps: CatalogApp[];
  search: string;
  activeNav: NavId;
  installTargets: InstallTarget[];
  selectedDevices: string[];
  selectedBackends: string[];
  setSelectedBackends: React.Dispatch<React.SetStateAction<string[]>>;
  compatMap: Map<string, ResolveResponse>;
}) {
  // --- Filtering for non-discover views ---
  const NAV_TYPE_MAP: Record<NavId, string[]> = {
    discover: [],
    apps: ["streaming-app", "ai-app", "productivity", "home", "monitoring", "automation", "image-gen", "voice", "video-gen", "plugin"],
    studios: ["studio"],
    agents: ["agent-framework"],
    models: ["model", "llm-runtime"],
    services: ["service", "infrastructure"],
    mcp: ["mcp"],
    devtools: ["dev-tool"],
    installed: [],
    updates: [],
  };

  const searchFiltered = useMemo(() => {
    if (!search) return apps;
    const q = search.toLowerCase();
    return apps.filter((a) => a.name.toLowerCase().includes(q) || a.description.toLowerCase().includes(q));
  }, [apps, search]);

  const navFiltered = useMemo(() => {
    if (activeNav === "discover") return searchFiltered;
    if (activeNav === "installed") return searchFiltered.filter((a) => a.installed);
    // Updates lists only installed apps that actually have a newer version
    // available, not every installed app. No update-check feed exists yet, so
    // this is empty until one lands (see the "up to date" empty state below).
    if (activeNav === "updates") return searchFiltered.filter((a) => a.installed && a.update_available === true);
    const types = NAV_TYPE_MAP[activeNav] ?? [];
    if (types.length === 0) return searchFiltered;
    return searchFiltered.filter((a) => types.includes(a.type) || types.includes(a.category ?? ""));
  }, [activeNav, searchFiltered]);

  const selectedDeviceObjs = installTargets.filter((t) => selectedDevices.includes(t.name));
  const tierFilterResult = filterCatalog(navFiltered, selectedDeviceObjs, selectedBackends);

  const filtered: CatalogApp[] = [];
  const incompatible: CatalogApp[] = [...tierFilterResult.incompatible];
  for (const app of tierFilterResult.compatible) {
    if (app.type === "model" && !compatFromResolver(app.id, compatMap, false)) {
      incompatible.push(app);
    } else {
      filtered.push(app);
    }
  }

  const availableBackends = useMemo(() => {
    if (selectedDevices.length === 0) return [];
    const selDevObjs = installTargets.filter((t) => selectedDevices.includes(t.name));
    const tiers = new Set(selDevObjs.map((d) => d.tier_id).filter(Boolean) as string[]);
    const types = NAV_TYPE_MAP[activeNav] ?? [];
    const sourceApps = types.length === 0 ? apps : apps.filter((a) => types.includes(a.type) || types.includes(a.category ?? ""));
    const out = new Set<string>();
    for (const app of sourceApps) {
      if (!app.hardware_tiers) continue;
      const tierMatch = [...tiers].some((t) => app.hardware_tiers![t] !== undefined && app.hardware_tiers![t] !== "unsupported");
      if (!tierMatch) continue;
      for (const v of app.variants ?? []) for (const b of v.backend ?? []) out.add(b);
    }
    return Array.from(out).sort();
  }, [selectedDevices, installTargets, apps, activeNav]);

  useEffect(() => {
    if (availableBackends.length === 0) { if (selectedBackends.length > 0) setSelectedBackends([]); return; }
    const availSet = new Set(availableBackends);
    const dropped = selectedBackends.filter((b) => !availSet.has(b));
    if (dropped.length > 0) setSelectedBackends((prev) => prev.filter((b) => availSet.has(b)));
  }, [availableBackends, selectedBackends]);

  return { filtered, incompatible, availableBackends, selectedDeviceObjs };
}
