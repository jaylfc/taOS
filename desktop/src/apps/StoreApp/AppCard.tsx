import type { CatalogApp, InstallTarget } from "./types";
import type { ResolveResponse } from "./resolver-types";
import { InstallProvider } from "./install-engine";
import { StoreContext } from "./store-context";
import { AppRow } from "./AppRow";

/** One app's row on its own, with what it needs to install and remove. */
export function AppCard({ app, affected, onInstall, onUninstall, installTargets, runtimeHost, defaultTargetRemote, resolveResponse, recommendedFramework }: {
  app: CatalogApp;
  affected: number;
  onInstall: (id: string) => void;
  onUninstall: (id: string) => void;
  installTargets: InstallTarget[];
  runtimeHost: string | null;
  defaultTargetRemote?: string;
  resolveResponse?: ResolveResponse;
  recommendedFramework?: string;
}) {
  return (
    <InstallProvider onInstall={onInstall} onUninstall={onUninstall}>
      <StoreContext.Provider value={{
        installTargets,
        runtimeHosts: { [app.id]: runtimeHost },
        compatMap: new Map(resolveResponse ? [[app.id, resolveResponse]] : []),
        recommendedFramework: recommendedFramework ?? "",
        affected: () => affected,
        openApp: () => {},
      }}>
        <AppRow app={app} target={defaultTargetRemote ?? "local"} canRemove />
      </StoreContext.Provider>
    </InstallProvider>
  );
}
