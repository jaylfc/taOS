import { useEffect, useMemo } from "react";
import type { CatalogApp, InstallTarget } from "./types";
import type { ResolveResponse } from "./resolver-types";
import { filterCatalog, compatFromResolver } from "./filter";
import { inSection, type SectionId } from "./sections";

/** The backends that run some app of `source` on one of the chosen devices. */
function backendsFor(source: CatalogApp[], installTargets: InstallTarget[], selectedDevices: string[]): string[] {
  const tiers = installTargets.filter((t) => selectedDevices.includes(t.name)).map((d) => d.tier_id).filter(Boolean) as string[];
  const out = new Set<string>();
  for (const app of source) {
    const fits = app.hardware_tiers;
    if (!fits || !tiers.some((t) => fits[t] !== undefined && fits[t] !== "unsupported")) continue;
    for (const v of app.variants ?? []) for (const b of v.backend ?? []) out.add(b);
  }
  return Array.from(out);
}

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

  // what the whole catalogue offers on the chosen devices: a section that
  // happens to have none of a backend says nothing about the choice
  const offered = useMemo(() => backendsFor(apps, installTargets, selectedDevices), [apps, installTargets, selectedDevices]);
  const availableBackends = useMemo(() => {
    const here = section === "discover" || section === "studios" ? apps : apps.filter((a) => inSection(a, section));
    const out = new Set(backendsFor(here, installTargets, selectedDevices));
    // a chosen backend stays on the bar, so it can be switched off where it narrows the list
    for (const b of selectedBackends) if (offered.includes(b)) out.add(b);
    return Array.from(out).sort();
  }, [apps, section, installTargets, selectedDevices, selectedBackends, offered]);

  // a remembered backend that is no longer on offer anywhere is let go
  useEffect(() => {
    if (apps.length === 0) return;
    if (selectedBackends.some((b) => !offered.includes(b))) onBackendsChange?.(selectedBackends.filter((b) => offered.includes(b)));
  }, [apps, offered, selectedBackends, onBackendsChange]);

  return { filtered, incompatible, availableBackends, selectedDeviceObjs };
}
