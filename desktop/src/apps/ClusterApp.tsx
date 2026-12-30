import { useState } from "react";
import { Plus, X } from "lucide-react";
import { Button } from "@/components/ui";
import { ConfirmDialog } from "@/components/ConfirmDialog";
import { MobileSplitView } from "@/components/mobile/MobileSplitView";
import { CollectorList } from "@/components/DeviceRights";
import { OptimiserSuggestionItem } from "./ClusterApp.suggestions";
import { CapabilityMapList, CapabilityMapDetail, PlacementOverview } from "./ClusterApp.capabilityMap";
import { ClusterResourcesPanel } from "./ClusterApp.resources";
import { WorkerListCard } from "./cluster/WorkerListCard";
import { DeviceListCard } from "./cluster/DeviceListCard";
import { WorkerDetail } from "./cluster/WorkerDetail";
import { DeviceDetail } from "./cluster/DeviceDetail";
import { AddDeviceDialog } from "./cluster/AddDeviceDialog";
import { ClusterToolbar } from "./cluster/ClusterToolbar";
import { useCluster, type Tab } from "./cluster/useCluster";
import type { ClusterDevice } from "@/lib/cluster";

export function ClusterApp({ windowId: _windowId }: { windowId: string }) {
  const [activeTab, setActiveTab] = useState<Tab>("nodes");
  const [addOpen, setAddOpen] = useState(false);
  const [confirmDialog, setConfirmDialog] = useState<{
    title: string;
    message: string;
    onConfirm: () => void;
  } | null>(null);
  const c = useCluster(activeTab, setConfirmDialog);

  const clearSelection = () => { c.setSelected(null); c.setSelectedDevice(null); };
  const refresh = activeTab === "devices" ? c.fetchDevices
    : activeTab === "map" ? c.fetchMap
      : activeTab === "resources" ? c.fetchResources
        : c.fetchWorkers;

  return (
    <div className="flex flex-col h-full min-h-0 overflow-hidden bg-shell-bg text-shell-text select-none">
      <ClusterToolbar
        activeTab={activeTab}
        setActiveTab={setActiveTab}
        clearSelection={clearSelection}
        workersCount={c.workers.length}
        devicesCount={c.devices.length}
        resourcesCount={c.clusterResources?.resources.length ?? 0}
        capabilitiesCount={c.clusterMap?.capabilities.length ?? 0}
        nodesCount={c.clusterMap?.nodes.length ?? 0}
        sortKey={c.sortKey}
        setSortKey={c.setSortKey}
        onAddDevice={() => setAddOpen(true)}
        onRefresh={refresh}
      />

      {c.optimiseResult && (
        <div role="region" aria-label="Optimiser suggestions" className="px-4 py-2 border-b border-white/5 bg-white/[0.02] shrink-0">
          <div className="flex items-start justify-between gap-2">
            <div className="flex-1 min-w-0">
              <p className="text-xs font-medium text-shell-text-tertiary mb-1">Summary</p>
              <p className="text-xs text-shell-text">{c.optimiseResult.summary}</p>
              {(c.optimiseResult.suggestions?.length ?? 0) > 0 && (
                <div className="mt-2 space-y-1">
                  <p className="text-xs font-medium text-shell-text-tertiary">Suggestions</p>
                  <ul className="space-y-1" role="list">
                    {(c.optimiseResult.suggestions ?? []).map((s, i) => (
                      <OptimiserSuggestionItem key={`suggestion-${i}`} suggestion={s} />
                    ))}
                  </ul>
                </div>
              )}
            </div>
            <Button variant="ghost" size="icon" onClick={() => c.setOptimiseResult(null)} aria-label="Dismiss optimiser suggestions" className="shrink-0 text-shell-text-tertiary hover:text-shell-text">
              <X size={14} />
            </Button>
          </div>
        </div>
      )}

      <div className="flex-1 min-h-0 overflow-hidden">
        {activeTab === "resources" ? (
          <div id="cluster-resources-panel" role="tabpanel" aria-label="Cluster resources" className="h-full overflow-y-auto">
            <ClusterResourcesPanel data={c.clusterResources} loading={c.resourcesLoading} error={c.resourcesError} />
          </div>
        ) : (
        <MobileSplitView
          listTitle={activeTab === "devices" ? "Cluster devices" : activeTab === "map" ? "Capabilities" : "Cluster"}
          detailTitle={activeTab === "devices" ? c.selectedDevice ?? "" : activeTab === "map" ? c.selectedCapability ?? "Placement" : c.selectedWorker?.name ?? ""}
          listWidth={288}
          selectedId={activeTab === "devices" ? c.selectedDevice : activeTab === "map" ? c.selectedCapability : c.selected}
          onBack={() => { c.userNavigatedBack.current = true; if (activeTab === "devices") c.setSelectedDevice(null); else if (activeTab === "map") c.setSelectedCapability(null); else c.setSelected(null); }}
          list={
            activeTab === "devices" ? (
              <div className="p-3 space-y-2" aria-label="Cluster device list">
                {c.devicesError && <p className="text-[11px] text-red-300 mb-2" role="alert">{c.devicesError}</p>}
                {c.devicesLoading ? (
                  <div className="text-[11px] text-shell-text-tertiary px-2 py-6 text-center">Loading devices...</div>
                ) : c.devices.length === 0 ? (
                  <p className="text-[11px] text-shell-text-tertiary text-center py-6">No devices paired yet.</p>
                ) : (
                  c.devices.slice().sort((a, b) => (a.display_name || a.device_id).localeCompare(b.display_name || b.device_id)).map((d) => (
                    <DeviceListCard key={d.device_id} device={d} selected={c.selectedDevice === d.device_id}
                      onSelect={() => { c.userNavigatedBack.current = false; c.setSelectedDevice(d.device_id); }}
                      onRevoke={c.handleDeviceRevoke} onBlock={c.handleDeviceBlock} onUnblock={c.handleDeviceUnblock} />
                  ))
                )}
                <CollectorList />
              </div>
            ) : activeTab === "map" ? (
              <div className="p-3 space-y-2" aria-label="Cluster capability map">
                <CapabilityMapList map={c.clusterMap} selected={c.selectedCapability}
                  onSelect={(capability) => { c.userNavigatedBack.current = false; c.setSelectedCapability(capability); }}
                  loading={c.mapLoading} error={c.mapError} />
              </div>
            ) : (
              <div className="p-3 space-y-2" aria-label="Cluster worker list">
                {c.workersError && <p className="text-[11px] text-red-300 mb-2" role="alert">{c.workersError}</p>}
                {c.loading ? (
                  <div className="text-[11px] text-shell-text-tertiary px-2 py-6 text-center">Loading workers...</div>
                ) : c.sortedWorkers.length === 0 ? (
                  <div className="flex flex-col items-center gap-2 py-6 text-center">
                    <p className="text-[11px] text-shell-text-tertiary">No workers registered yet.</p>
                    <Button variant="secondary" size="sm" onClick={() => setAddOpen(true)} className="gap-1.5" aria-label="Add a device">
                      <Plus size={14} />Add device
                    </Button>
                    <a href="https://github.com/jaylfc/taOS#distributed-compute-cluster" target="_blank" rel="noopener noreferrer" className="text-[10px] text-shell-text-tertiary hover:text-shell-text-secondary underline underline-offset-2" aria-label="How to add a worker (opens docs in new tab)">
                      or read the docs
                    </a>
                  </div>
                ) : (
                  c.sortedWorkers.map((w) => (
                    <WorkerListCard key={w.name} worker={w} selected={c.selected === w.name} onSelect={() => { c.userNavigatedBack.current = false; c.setSelected(w.name); }} />
                  ))
                )}
              </div>
            )
          }
          detail={
            activeTab === "devices" ? (
              c.selectedDevice ? (
                <DeviceDetail device={c.devices.find((d) => d.device_id === c.selectedDevice) as ClusterDevice}
                  onRevoke={c.handleDeviceRevoke} onBlock={c.handleDeviceBlock} onUnblock={c.handleDeviceUnblock} busy={c.busy} />
              ) : (
                <div className="flex items-center justify-center h-full text-shell-text-tertiary text-sm">{c.devicesLoading ? "Loading..." : "No device selected"}</div>
              )
            ) : activeTab === "map" ? (
              c.selectedCapability ? <CapabilityMapDetail map={c.clusterMap} capability={c.selectedCapability} /> : <PlacementOverview map={c.clusterMap} />
            ) : c.selectedWorker ? (
              <WorkerDetail worker={c.selectedWorker} onRefresh={c.fetchWorkers} onDeregister={c.handleDeregister} onOptimise={c.handleOptimise}
                onNodeRevoke={c.handleNodeRevoke} onNodeBlock={c.handleNodeBlock} onNodeUnblock={c.handleNodeUnblock} onDrain={c.handleDrain} busy={c.busy} />
            ) : (
              <div className="flex items-center justify-center h-full text-shell-text-tertiary text-sm">{c.loading ? "Loading..." : "No worker selected"}</div>
            )
          }
        />
        )}
      </div>

      <AddDeviceDialog open={addOpen} onClose={() => setAddOpen(false)} showToast={c.showToast} fetchWorkers={c.fetchWorkers} />

      {confirmDialog && (
        <ConfirmDialog open={true} title={confirmDialog.title} message={confirmDialog.message} confirmLabel="Revoke" danger={true}
          onConfirm={confirmDialog.onConfirm} onCancel={() => setConfirmDialog(null)} />
      )}

      {c.toast && (
        <div role="status" aria-live="polite" className="absolute bottom-4 left-1/2 -translate-x-1/2 px-3 py-2 rounded-lg bg-shell-surface border border-white/10 text-xs text-shell-text shadow-2xl">
          {c.toast}
        </div>
      )}
    </div>
  );
}
