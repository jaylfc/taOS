import { Package } from "lucide-react";
import type { LatestVersion } from "@/lib/framework-api";
import type { CatalogApp, InstallTarget } from "./types";
import type { ResolveResponse } from "./resolver-types";
import { IncompatibleToggle } from "./IncompatibleToggle";
import { TaosAppsSection } from "./TaosAppsSection";
import { ImportAppButton } from "./ImportAppButton";
import { AppCard } from "./AppCard";
import { getApp } from "@/registry/app-registry";
import { NAV, type NavId } from "./nav";

export function GridView({
  activeNav, searching, search, filtered, incompatible, optionalCatalog, latest, agentList, installTargets,
  runtimeHosts, selectedDevices, compatMap, recommendedFramework, handleInstall, handleUninstall,
}: {
  activeNav: NavId;
  searching: boolean;
  search: string;
  filtered: CatalogApp[];
  incompatible: CatalogApp[];
  optionalCatalog: Array<{ id: string; version: string; installed: boolean; update_available: boolean }>;
  latest: Record<string, LatestVersion>;
  agentList: any[];
  installTargets: InstallTarget[];
  runtimeHosts: Record<string, string | null>;
  selectedDevices: string[];
  compatMap: Map<string, ResolveResponse>;
  recommendedFramework: string;
  handleInstall: (id: string) => void;
  handleUninstall: (id: string) => void;
}) {
  return (
    <>
      {activeNav === "apps" && !searching && <TaosAppsSection />}
      <div className="mb-4 flex items-baseline justify-between">
        <div>
          <h2 className="text-[17px] font-bold text-shell-text">{searching ? `Results for "${search.trim()}"` : NAV.find((n) => n.id === activeNav)?.label}</h2>
          <p className="text-[12px] text-shell-text-tertiary mt-0.5">{filtered.length} apps</p>
        </div>
        {activeNav === "apps" && !searching && <ImportAppButton />}
      </div>
      {activeNav === "updates" && (() => {
        const updatableOptional = optionalCatalog.filter((e) => e.installed && e.update_available);
        if (updatableOptional.length === 0) return null;
        return (
          <div className="mb-4">
            <h3 className="text-[13px] font-semibold text-shell-text mb-2">taOS Apps</h3>
            <div className="flex flex-col gap-1">
              {updatableOptional.map((entry) => {
                const meta = getApp(entry.id);
                return (
                  <div key={entry.id} className="flex items-center gap-3 px-3 py-2.5 rounded-xl bg-shell-surface border border-shell-border">
                    <span className="text-[12.5px] font-medium text-shell-text">{meta?.name ?? entry.id}</span>
                    <span className="font-mono text-[10px] text-shell-text-tertiary">{entry.version}</span>
                    <span className="text-[9px] font-semibold uppercase tracking-wider px-1.5 py-0.5 rounded bg-shell-surface-active text-shell-text-tertiary border border-shell-border-strong">Core</span>
                    <span className="ml-auto text-[11px] text-amber-300/80">Included in next system update</span>
                  </div>
                );
              })}
            </div>
          </div>
        );
      })()}
      {searching && filtered.length === 0 ? (
        <div className="flex flex-col items-center justify-center h-40 text-shell-text-tertiary text-sm gap-2">
          <Package className="w-8 h-8" />
          <span>No matches for &ldquo;{search.trim()}&rdquo;</span>
        </div>
      ) : activeNav === "updates" && filtered.length === 0 ? (
        optionalCatalog.some((e) => e.installed && e.update_available) ? null : (
          <div className="flex flex-col items-center justify-center h-40 text-shell-text-tertiary text-sm gap-2">
            <Package className="w-8 h-8" />
            <span>You&rsquo;re all up to date</span>
          </div>
        )
      ) : activeNav === "installed" && filtered.length === 0 ? (
        <div className="flex flex-col items-center justify-center h-40 text-shell-text-tertiary text-sm gap-2">
          <Package className="w-8 h-8" />
          <span>Nothing installed yet</span>
        </div>
      ) : activeNav === "models" && filtered.length === 0 ? (
        <div className="p-6 text-center opacity-70 text-shell-text-secondary text-sm">
          No models cached. <b>taOSmd</b> handles memory by default on every agent.
        </div>
      ) : filtered.length === 0 ? (
        <div className="flex flex-col items-center justify-center h-40 text-shell-text-tertiary text-sm gap-2">
          <Package className="w-8 h-8" />
          <span>No apps in this category</span>
        </div>
      ) : (
        <div className="grid grid-cols-[repeat(auto-fill,minmax(240px,1fr))] gap-4">
          {filtered.map((app) => {
            const latestForApp = latest[app.id];
            const affected = app.type === "agent-framework"
              ? agentList.filter((a: any) => a.framework === app.id && a.framework_version_sha && latestForApp && latestForApp.sha !== a.framework_version_sha).length
              : 0;
            return (
              <AppCard
                key={app.id}
                app={app}
                affected={affected}
                onInstall={handleInstall}
                onUninstall={handleUninstall}
                installTargets={installTargets}
                runtimeHost={runtimeHosts[app.id] ?? null}
                defaultTargetRemote={selectedDevices.length === 1 ? selectedDevices[0] : undefined}
                resolveResponse={compatMap.get(app.id)}
                recommendedFramework={recommendedFramework}
              />
            );
          })}
        </div>
      )}
      {incompatible.length > 0 && (
        <IncompatibleToggle count={incompatible.length} compatibleCount={filtered.length}>
          <div className="grid grid-cols-[repeat(auto-fill,minmax(240px,1fr))] gap-4 mt-2">
            {incompatible.map((app) => (
              <AppCard
                key={app.id}
                app={app}
                affected={0}
                onInstall={handleInstall}
                onUninstall={handleUninstall}
                installTargets={installTargets}
                runtimeHost={runtimeHosts[app.id] ?? null}
                defaultTargetRemote={selectedDevices.length === 1 ? selectedDevices[0] : undefined}
                resolveResponse={compatMap.get(app.id)}
                recommendedFramework={recommendedFramework}
              />
            ))}
          </div>
        </IncompatibleToggle>
      )}
    </>
  );
}
