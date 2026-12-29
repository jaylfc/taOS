import { createContext, useContext } from "react";
import type { CatalogApp, InstallTarget } from "./types";
import type { ResolveResponse } from "./resolver-types";

/** What every row and page of the Store needs to know. */
export interface StoreInfo {
  installTargets: InstallTarget[];
  runtimeHosts: Record<string, string | null>;
  compatMap: Map<string, ResolveResponse>;
  recommendedFramework: string;
  /** Agents still on an older version of this framework. */
  affected: (app: CatalogApp) => number;
  /** `target` is the machine of the list it was opened from. */
  openApp: (app: CatalogApp, target: string) => void;
  /** A phone row only says Installed; the app's page has the actions. */
  phone?: boolean;
}

const DEFAULTS: StoreInfo = {
  installTargets: [], runtimeHosts: {}, compatMap: new Map(), recommendedFramework: "",
  affected: () => 0, openApp: () => {},
};

export const StoreContext = createContext<StoreInfo>(DEFAULTS);
export const useStore = () => useContext(StoreContext);
