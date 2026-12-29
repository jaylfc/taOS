import { useEffect, useMemo } from "react";
import type { CatalogApp, InstallTarget } from "./types";
import type { ResolveResponse } from "./resolver-types";
import { filterCatalog, compatFromResolver } from "./filter";
import { inSection, type SectionId } from "./sections";

/** What the section, search, machines and backends leave of the catalogue. */
export function useStoreFiltering({ apps, query, section, installTargets, selectedDevices, selectedBackends, compatMap, onBackendsChange }: {
  apps: CatalogApp[];
  query: string;
  section: SectionId;
  installTargets: InstallTarget[];
  selectedDevices: string[];
  selectedBackends: string[];
  compatMap: Map<string, ResolveResponse>;
  onBackendsChange?: (next: string[]) => void;
}) {
  const searchFiltered = useMemo(() => {
    if (!query) return apps;
    const q = query.toLowerCase();
    return apps.filter((a) => a.name.toLowerCase().includes(q) || a.description.toLowerCase().includes(q));
  }, [apps, query]);

  // Discover and Studios have no list of their own to search: all of it.
  const whole = section === "discover" || section === "studios";
  const inView = whole ? searchFiltered : searchFiltered.filter((a) => inSection(a, section));

  const selectedDeviceObjs = installTargets.filter((t) => selectedDevices.includes(t.name));
  const byTier = filterCatalog(inView, selectedDeviceObjs, selectedBackends);
  const filtered: CatalogApp[] = [];
  const incompatible: CatalogApp[] = [...byTier.incompatible];
  for (const app of byTier.compatible) {
    if (app.type === "model" && !compatFromResolver(app.id, compatMap, false)) incompatible.push(app);
    else filtered.push(app);
  }

  const availableBackends = useMemo(() => {
    if (selectedDevices.length === 0) return [];
    const tiers = new Set(installTargets.filter((t) => selectedDevices.includes(t.name)).map((d) => d.tier_id).filter(Boolean) as string[]);
    const source = section === "discover" || section === "studios" ? apps : apps.filter((a) => inSection(a, section));
    const out = new Set<string>();
    for (const app of source) {
      if (!app.hardware_tiers) continue;
      if (![...tiers].some((t) => app.hardware_tiers![t] !== undefined && app.hardware_tiers![t] !== "unsupported")) continue;
      for (const v of app.variants ?? []) for (const b of v.backend ?? []) out.add(b);
    }
    return Array.from(out).sort();
  }, [selectedDevices, installTargets, apps, section]);

  // a remembered backend that is no longer on offer is let go
  useEffect(() => {
    // Themes lists no catalogue apps, which says nothing about a backend
    if (apps.length === 0 || section === "themes") return;
    const offered = new Set(availableBackends);
    if (selectedBackends.some((b) => !offered.has(b))) onBackendsChange?.(selectedBackends.filter((b) => offered.has(b)));
  }, [apps, section, availableBackends, selectedBackends, onBackendsChange]);

  return { filtered, incompatible, availableBackends, selectedDeviceObjs };
}
