import { useState, useEffect, useCallback, useRef } from "react";
import { useLatest } from "@/hooks/use-overlap";
import { fetchLatestFrameworks, LatestVersion } from "@/lib/framework-api";
import type { CatalogApp, InstallTarget } from "./types";
import { type ResolveResponse, resolveModels } from "./resolver-types";
import { loadFilter, saveFilter } from "./storage";
import { emitAppEvent, APP_INSTALLED } from "@/lib/app-event-bus";
import { fetchInstallTargets, fetchRuntimeHosts, withoutRuntimeHost } from "./runtime-host";
import { HOMELAB_APPS, MOCK_APPS, COVER_BY_ID } from "./catalog-data";

/** The catalogue, the machines and the remembered filters of the Store. */
export function useStoreData() {
  const [apps, setApps] = useState<CatalogApp[]>([]);
  const [loading, setLoading] = useState(true);
  const [offline, setOffline] = useState(false);
  const [latest, setLatest] = useState<Record<string, LatestVersion>>({});
  const [agentList, setAgentList] = useState<any[]>([]);
  const [installTargets, setInstallTargets] = useState<InstallTarget[]>([{ name: "local", label: "Controller", type: "local" }]);
  // false until the controller has named its machines; [local] is only a start
  const [targetsKnown, setTargetsKnown] = useState(false);
  const [runtimeHosts, setRuntimeHosts] = useState<Record<string, string | null>>({});
  const [selectedDevices, setDevices] = useState<string[]>([]);
  const [selectedBackends, setBackends] = useState<string[]>([]);
  // a filter somebody set is not replaced by the remembered one
  const touched = useRef({ devices: false, backends: false });
  const setSelectedDevices = useCallback((next: string[]) => { touched.current.devices = true; setDevices(next); }, []);
  const setSelectedBackends = useCallback((next: string[]) => { touched.current.backends = true; setBackends(next); }, []);
  // answers are asked for again by Try again and by each install
  const take = useLatest();
  const [compatMap, setCompatMap] = useState<Map<string, ResolveResponse>>(new Map());
  const [optionalCatalog, setOptionalCatalog] = useState<Array<{ id: string; version: string; installed: boolean; update_available: boolean }>>([]);
  const [recommendedFramework, setRecommendedFramework] = useState<string>("");

  const userId = typeof window !== "undefined" ? window.localStorage.getItem("taos.user.id") || "anon" : "anon";
  const profileId = typeof window !== "undefined" ? window.localStorage.getItem("taos.profile.id") || "default" : "default";

  // The install targets name the machines in runtime_host, so both are
  // fetched together: a targets request that failed is made up for by the
  // next install or uninstall.
  const refreshInstalled = useCallback((changedId?: string) => {
    if (changedId) setRuntimeHosts((prev) => withoutRuntimeHost(prev, changedId));
    // an install or removal: where apps ran before it is old news
    if (changedId) take("hosts")();
    const targets = take("targets");
    const running = take("hosts");
    void fetchInstallTargets().then((data) => { if (data && targets()) { setInstallTargets(data); setTargetsKnown(true); } });
    void fetchRuntimeHosts().then((hosts) => { if (hosts && running()) setRuntimeHosts(hosts); });
  }, [take]);

  // One count for catalogue requests and for finished installs, so an answer
  // knows what happened after it was asked for.
  const clock = useRef(0);
  const shownRequest = useRef(0);
  const changed = useRef(new Map<string, { at: number; installed: boolean }>());

  const fetchCatalog = useCallback(async () => {
    const asked = ++clock.current;
    try {
      const res = await fetch("/api/store/catalog", { headers: { Accept: "application/json" } });
      const ct = res.headers.get("content-type") ?? "";
      if (res.ok && ct.includes("application/json")) {
        const data = await res.json();
        if (Array.isArray(data)) {
          if (asked < shownRequest.current) return true; // a newer answer is already shown
          shownRequest.current = asked;
          const normalized: CatalogApp[] = data.map((a: Record<string, unknown>) => ({
            id: String(a.id),
            name: String(a.name ?? a.id),
            type: String(a.type ?? "plugin"),
            category: a.category ? String(a.category) : undefined,
            version: String(a.version ?? ""),
            description: String(a.description ?? ""),
            installed: Boolean(a.installed),
            retired: a.retired === true || undefined,
            compat: (a.compat as CatalogApp["compat"]) ?? "green",
            install_method: a.install_method ? String(a.install_method) : undefined,
            hardware_tiers: (a.hardware_tiers as Record<string, unknown>) ?? undefined,
            variants: (a.variants as CatalogApp["variants"]) ?? undefined,
            repo: a.repo ? String(a.repo) : undefined,
            iconSlug: a.iconSlug ? String(a.iconSlug) : undefined,
            stars: typeof a.stars === "number" ? a.stars : undefined,
            tagline: a.tagline ? String(a.tagline) : undefined,
            cover: a.cover ? String(a.cover) : undefined,
            coverImage: a.coverImage ? String(a.coverImage) : COVER_BY_ID[String(a.id)]?.coverImage,
            license: a.license ? String(a.license) : undefined,
            weights_license: a.weights_license ? String(a.weights_license) : undefined,
            license_class: a.license_class ? String(a.license_class) : undefined,
            update_available: Boolean(a.update_available),
            upstream_version: a.upstream_version ? String(a.upstream_version) : null,
            upstream_pinned_version: a.upstream_pinned_version ? String(a.upstream_pinned_version) : null,
            upstream_update_available: a.upstream_update_available === true ? true : (a.upstream_update_available === false ? false : null),
            upstream_checked_at: typeof a.upstream_checked_at === "number" ? a.upstream_checked_at : null,
          }));
          // Merge homelab apps: only add those not already in the catalog
          const catalogIds = new Set(normalized.map((a) => a.id));
          const extra = HOMELAB_APPS.filter((a) => !catalogIds.has(a.id));
          setApps([...normalized, ...extra].map((a) => {
            const change = changed.current.get(a.id);
            return change && change.at > asked ? { ...a, installed: change.installed } : a;
          }));
          setOffline(false);
          setLoading(false);
          return true;
        }
      }
    } catch { /* fall through */ }
    return false;
  }, []);

  useEffect(() => {
    let cancelled = false;
    (async () => {
      const ok = await fetchCatalog();
      // Nothing on the built-in list is known to be installed, so none of it says so.
      if (!ok && !cancelled) { setApps(MOCK_APPS.map((a) => ({ ...a, installed: false }))); setOffline(true); setLoading(false); }
    })();
    return () => { cancelled = true; };
  }, [fetchCatalog]);

  useEffect(() => {
    const modelIds = apps.filter((a) => a.type === "model").map((a) => a.id);
    if (modelIds.length === 0) return;
    let cancelled = false;
    const run = async () => {
      const next = await resolveModels(modelIds, "auto", {
        onProgress: (m) => {
          if (!cancelled) setCompatMap(m);
        },
        isCancelled: () => cancelled,
      });
      if (!cancelled) setCompatMap(next);
    };
    run().catch(() => {});
    return () => { cancelled = true; };
  }, [apps]);

  // What is said about the apps besides the catalogue; "Try again" asks it all again.
  const fetchAbout = useCallback(() => {
    const hardware = take("hardware");
    const frameworks = take("frameworks");
    const agents = take("agents");
    const optional = take("optional");
    fetch("/api/hardware", { headers: { Accept: "application/json" } })
      .then((r) => r.ok ? r.json() : null).then((data) => { if (data && hardware()) setRecommendedFramework(String(data.recommended_framework ?? "")); }).catch(() => {});
    fetchLatestFrameworks().then((data) => { if (frameworks()) setLatest(data); }).catch(() => {});
    fetch("/api/agents").then((r) => r.ok ? r.json() : null).then((j) => { if (j && agents()) setAgentList(Array.isArray(j) ? j : (j.agents ?? [])); }).catch(() => {});
    fetch("/api/apps/optional/catalog", { headers: { Accept: "application/json" } }).then((r) => r.ok ? r.json() : null).then((data) => { if (Array.isArray(data?.apps) && optional()) setOptionalCatalog(data.apps); }).catch(() => {});
    refreshInstalled();
  }, [refreshInstalled, take]);
  useEffect(() => { fetchAbout(); }, [fetchAbout]);

  const [hydrated, setHydrated] = useState(false);
  useEffect(() => {
    if (hydrated) return;
    // checked against stand-ins, a remembered machine or backend would be lost
    if (!targetsKnown || loading || offline || apps.length === 0) return;
    const validDevices = installTargets.map((t) => t.name);
    const validBackends = Array.from(new Set(apps.flatMap((a) => (a.variants ?? []).flatMap((v) => v.backend ?? []).concat(a.install_method ? [a.install_method] : []))));
    const persisted = loadFilter(userId, profileId, validDevices, validBackends);
    if (!touched.current.devices) setDevices(persisted.devices);
    if (!touched.current.backends) setBackends(persisted.backends);
    setHydrated(true);
  }, [hydrated, targetsKnown, loading, offline, installTargets, apps, userId, profileId]);

  useEffect(() => { if (hydrated) saveFilter(userId, profileId, { devices: selectedDevices, backends: selectedBackends }); }, [hydrated, selectedDevices, selectedBackends, userId, profileId]);

  const handleInstall = useCallback((id: string) => {
    changed.current.set(id, { at: ++clock.current, installed: true });
    setApps((prev) => prev.map((a) => a.id === id ? { ...a, installed: true } : a));
    refreshInstalled(id);
    emitAppEvent(APP_INSTALLED, id);
  }, [refreshInstalled]);

  const handleUninstall = useCallback((id: string) => {
    changed.current.set(id, { at: ++clock.current, installed: false });
    setApps((prev) => prev.map((a) => a.id === id ? { ...a, installed: false } : a));
    refreshInstalled(id);
  }, [refreshInstalled]);

  return {
    apps, loading, latest, agentList, installTargets, runtimeHosts, selectedDevices, setSelectedDevices,
    selectedBackends, setSelectedBackends, compatMap, optionalCatalog, recommendedFramework, handleInstall, handleUninstall,
    offline, retry: () => { void fetchCatalog(); fetchAbout(); },
  };
}
