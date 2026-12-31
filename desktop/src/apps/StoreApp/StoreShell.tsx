import { useEffect, useId, useRef, useState, type KeyboardEvent } from "react";
import { Download } from "lucide-react";
import { PillTabs, RoundButton, SearchField } from "@/components/look";
import type { LatestVersion } from "@/lib/framework-api";
import type { CatalogApp, InstallTarget } from "./types";
import type { ResolveResponse } from "./resolver-types";
import { InstallProvider } from "./install-engine";
import { StoreContext, type StoreInfo } from "./store-context";
import { StoreSide } from "./StoreSide";
import { StorePages } from "./StorePages";
import { DeviceFilter } from "./DeviceSheet";
import { DetailPage } from "./DetailPage";
import { SECTIONS, type SectionId, resolveSection } from "./sections";
import type { OptionalEntry } from "./ListPage";

export interface StoreProps {
  /** The section to open with, also under a name it had before. */
  section?: string;
  apps: CatalogApp[];
  loading: boolean;
  installTargets: InstallTarget[];
  selectedDevices: string[];
  onDevicesChange: (next: string[]) => void;
  selectedBackends: string[];
  onBackendsChange?: (next: string[]) => void;
  compatMap: Map<string, ResolveResponse>;
  onInstall: (id: string) => void;
  onUninstall?: (id: string) => void;
  runtimeHosts?: Record<string, string | null>;
  latest?: Record<string, LatestVersion>;
  agentList?: Array<{ framework?: string; framework_version_sha?: string }>;
  optionalCatalog?: OptionalEntry[];
  recommendedFramework?: string;
  /** The catalogue did not answer: `apps` is the built-in list. */
  offline?: boolean;
  onRetry?: () => void;
}

/** The Store's frame, for a window and for a phone: sections, search, the page
 *  of one section and the page of one app. */
export function StoreShell(props: StoreProps & { phone?: boolean }) {
  const {
    apps, installTargets, onInstall, onUninstall = () => {}, runtimeHosts = {}, compatMap,
    latest = {}, agentList = [], recommendedFramework = "", offline = false, phone = false,
  } = props;
  const [section, setSection] = useState<SectionId>(() => resolveSection(props.section) ?? "discover");
  const [query, setQuery] = useState("");
  const [opened, setOpened] = useState<{ id: string; target: string } | null>(null);
  const restore = useRef(false);
  const tabs = useId();
  const opener = useRef<HTMLElement | null>(null);
  const scroller = useRef<HTMLDivElement>(null);
  const detail = apps.find((a) => a.id === opened?.id);

  const goto = (s: SectionId) => { setSection(s); setOpened(null); setQuery(""); };
  const search = (q: string) => { setQuery(q); if (q) setOpened(null); };
  useEffect(() => { if (scroller.current) scroller.current.scrollTop = 0; }, [section]);
  // back from an app's page to the row that opened it; only Back and Escape,
  // since typing in the search also closes the page and must keep the focus
  const back = () => { restore.current = true; setOpened(null); };
  useEffect(() => {
    if (!opened && restore.current) { restore.current = false; opener.current?.focus(); }
  }, [opened]);

  const info: StoreInfo = {
    phone,
    installTargets,
    runtimeHosts,
    compatMap,
    recommendedFramework,
    affected: (app) => {
      const newest = latest[app.id];
      if (app.type !== "agent-framework" || !newest) return 0;
      return agentList.filter((a) => a.framework === app.id && a.framework_version_sha && newest.sha !== a.framework_version_sha).length;
    },
    openApp: (app, target) => { opener.current = document.activeElement as HTMLElement | null; setOpened({ id: app.id, target }); },
  };

  // The first machine, as Discover has always done; lists take the one picked in the filter.
  const first = installTargets[0]?.name ?? "local";
  const only = props.selectedDevices.length === 1 ? props.selectedDevices[0]! : null;
  const listTarget = only ?? "local";
  // a phone's Discover is filtered too, so one chosen device is where Get installs
  const discoverTarget = phone && only ? only : first;

  // The machine the footer names, for the page on show: as StorePages, a search
  // turns Discover and Studios into a list. Studios and themes are the
  // controller's own, whatever the filter says.
  const shown = query.trim() && (section === "discover" || section === "studios") ? "apps" : section;
  const goesTo = shown === "discover" ? discoverTarget : shown === "studios" || shown === "themes" ? first : listTarget;

  const onKeyDown = (e: KeyboardEvent<HTMLDivElement>) => {
    // dialogs and menus sit outside this box and deal with their own Escape
    if (e.key === "Escape" && opened && !e.defaultPrevented && e.currentTarget.contains(e.target as Node)) {
      e.preventDefault();
      back();
    }
  };

  const deviceFilter = phone && installTargets.length > 1 && (
    <DeviceFilter installTargets={installTargets} selected={props.selectedDevices} onChange={props.onDevicesChange} />
  );

  return (
    <InstallProvider onInstall={onInstall} onUninstall={onUninstall}>
      <StoreContext.Provider value={info}>
        <div onKeyDown={onKeyDown} className="@container relative flex h-full overflow-hidden bg-shell-bg text-shell-text">
          {!phone && (
            <StoreSide apps={apps} current={section} query={query} onQuery={search} onGoto={goto} controller={installTargets[0]} target={installTargets.find((t) => t.name === goesTo)} page={opened && detail ? opened : null} targets={installTargets} offline={offline} />
          )}
          <div className="flex min-w-0 flex-1 flex-col">
            {phone && !detail && (
              <header className="flex shrink-0 flex-col gap-3 px-4 pb-2 pt-3">
                <div className="flex items-center gap-2">
                  <h1 className="m-0 min-w-0 flex-1 truncate text-[30px] font-bold leading-[38px] tracking-tight">Store</h1>
                  {deviceFilter}
                  <RoundButton icon={Download} label="Installed" onClick={() => goto("installed")} />
                </div>
                <SearchField value={query} onChange={search} label="Search the Store" placeholder="Search the Store" />
                <PillTabs id={tabs} label="Store sections" tabs={SECTIONS.map((s) => ({ id: s.id, label: s.label, panelId: `${tabs}-panel` }))} active={section} onSelect={(id) => goto(id as SectionId)} />
              </header>
            )}
            {/* kept while an app's page is open, so Back returns to the same place */}
            <div ref={scroller} hidden={!!detail} {...(phone ? { role: "tabpanel", id: `${tabs}-panel`, "aria-labelledby": `${tabs}-tab-${section}` } : {})} className="min-h-0 flex-1 overflow-y-auto">
              <StorePages {...props} section={section} query={query.trim()} phone={phone} target={discoverTarget} listTarget={listTarget} onGoto={goto} />
            </div>
            {detail && (
              <div className="min-h-0 flex-1 overflow-y-auto">
                <div className="mx-auto w-full max-w-[1000px] px-9 py-6 max-md:px-4">
                  <DetailPage app={detail} target={opened!.target} onBack={back} />
                </div>
              </div>
            )}
          </div>
        </div>
      </StoreContext.Provider>
    </InstallProvider>
  );
}
