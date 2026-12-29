import { useState } from "react";
import { Loader2 } from "lucide-react";
import { DevicePillBar, UnknownHardwareBanner } from "./DevicePillBar";
import { BackendPillBar } from "./BackendPillBar";
import { hasUnknownHardwareDevice } from "./filter";
import { useIsMobile } from "@/hooks/use-is-mobile";
import { MobileStore } from "./MobileStore";
import { StudiosView } from "./StudiosView";
import { DiscoverView } from "./DiscoverView";
import { DesktopSidebar } from "./DesktopSidebar";
import { GridView } from "./GridView";
import { useStoreData } from "./use-store-data";
import { useStoreFiltering } from "./use-store-filtering";
import type { NavId } from "./nav";

export { AppCard } from "./AppCard";

export function StoreApp({ windowId: _windowId }: { windowId: string }) {
  const isMobile = useIsMobile();
  const [search, setSearch] = useState("");
  const [activeNav, setActiveNav] = useState<NavId>("discover");
  const {
    apps, loading, latest, agentList, installTargets, runtimeHosts, selectedDevices, setSelectedDevices,
    selectedBackends, setSelectedBackends, compatMap, optionalCatalog, recommendedFramework, handleInstall, handleUninstall,
  } = useStoreData();

  const { filtered, incompatible, availableBackends, selectedDeviceObjs } = useStoreFiltering({
    apps, search, activeNav, installTargets, selectedDevices, selectedBackends, setSelectedBackends, compatMap,
  });

  // Hardware profile from first install target
  const primaryTarget = installTargets[0];
  const profileLabel = primaryTarget?.friendly_name ?? primaryTarget?.label ?? "Controller";
  const profileSub = primaryTarget?.tier_id ? primaryTarget.tier_id.replace(/-/g, " ") : "Connect a device";

  // When the user is searching, show the results grid even on the curated
  // Discover/Studios views (which otherwise ignore the search box).
  const searching = search.trim().length > 0;
  const showGrid = searching || (activeNav !== "discover" && activeNav !== "studios");

  // Mobile reads like the Apple App Store: bottom tab bar, full-width feed,
  // snap-scroll carousels and a full-screen search. Same data and install
  // handlers as desktop; only the presentation changes. The desktop render
  // path below is left untouched.
  if (isMobile) {
    return (
      <MobileStore
        apps={apps}
        loading={loading}
        installTargets={installTargets}
        selectedDevices={selectedDevices}
        onDevicesChange={setSelectedDevices}
        selectedBackends={selectedBackends}
        compatMap={compatMap}
        onInstall={handleInstall}
        runtimeHosts={runtimeHosts}
      />
    );
  }

  return (
    <div className="flex h-full overflow-hidden bg-shell-bg">
      <DesktopSidebar search={search} setSearch={setSearch} activeNav={activeNav} setActiveNav={setActiveNav} profileLabel={profileLabel} profileSub={profileSub} />

      {/* Main content */}
      <main className="flex-1 flex flex-col overflow-hidden">
        {/* Filters (device + backend) -- shown above all views */}
        <div className="shrink-0 px-6 pt-3 border-b border-shell-border">
          <DevicePillBar
            devices={installTargets}
            selected={selectedDevices}
            onChange={setSelectedDevices}
            showSkeleton={installTargets.length === 0 && loading}
          />
          {hasUnknownHardwareDevice(selectedDeviceObjs) && <UnknownHardwareBanner devices={selectedDeviceObjs} />}
          <BackendPillBar
            available={availableBackends}
            selected={selectedBackends}
            onChange={setSelectedBackends}
            disabled={selectedDevices.length === 0}
          />
        </div>

        <div className="flex-1 overflow-y-auto px-6 py-5">
          {loading ? (
            <div className="flex items-center justify-center h-40">
              <Loader2 className="w-6 h-6 text-shell-text-tertiary animate-spin" />
            </div>
          ) : activeNav === "studios" && !searching ? (
            <StudiosView />
          ) : activeNav === "discover" && !searching ? (
            <DiscoverView apps={apps} onInstall={handleInstall} installTargets={installTargets} />
          ) : showGrid ? (
            <GridView
              activeNav={activeNav} searching={searching} search={search} filtered={filtered} incompatible={incompatible}
              optionalCatalog={optionalCatalog} latest={latest} agentList={agentList} installTargets={installTargets}
              runtimeHosts={runtimeHosts} selectedDevices={selectedDevices} compatMap={compatMap}
              recommendedFramework={recommendedFramework} handleInstall={handleInstall} handleUninstall={handleUninstall}
            />
          ) : null}
        </div>
      </main>
    </div>
  );
}

export default StoreApp;
