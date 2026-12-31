import { useIsMobile } from "@/hooks/use-is-mobile";
import { MobileStore } from "./MobileStore";
import { StoreShell, type StoreProps } from "./StoreShell";
import { useStoreData } from "./use-store-data";

export { AppCard } from "./AppCard";

export function StoreApp({ windowId: _windowId, section }: { windowId: string; section?: string }) {
  const isMobile = useIsMobile();
  const data = useStoreData();
  const props: StoreProps = {
    apps: data.apps,
    loading: data.loading,
    installTargets: data.installTargets,
    selectedDevices: data.selectedDevices,
    onDevicesChange: data.setSelectedDevices,
    selectedBackends: data.selectedBackends,
    onBackendsChange: data.setSelectedBackends,
    compatMap: data.compatMap,
    onInstall: data.handleInstall,
    onUninstall: data.handleUninstall,
    runtimeHosts: data.runtimeHosts,
    latest: data.latest,
    agentList: data.agentList,
    optionalCatalog: data.optionalCatalog,
    recommendedFramework: data.recommendedFramework,
    offline: data.offline,
    onRetry: data.retry,
    section,
  };
  return isMobile ? <MobileStore {...props} /> : <StoreShell {...props} />;
}

export default StoreApp;
