import { Network, RefreshCw, Plus } from "lucide-react";
import { Button } from "@/components/ui";
import type { Tab } from "./useCluster";

type Props = {
  activeTab: Tab;
  setActiveTab: (t: Tab) => void;
  clearSelection: () => void;
  workersCount: number;
  devicesCount: number;
  resourcesCount: number;
  capabilitiesCount: number;
  nodesCount: number;
  sortKey: "name" | "status" | "last_seen";
  setSortKey: (v: "name" | "status" | "last_seen") => void;
  onAddDevice: () => void;
  onRefresh: () => void;
};

export function ClusterToolbar(p: Props) {
  const tabBtn = (tab: Tab, label: string, aria: string, role?: "tab") => (
    <button
      type="button"
      role={role}
      aria-selected={role ? p.activeTab === tab : undefined}
      aria-controls={tab === "resources" ? "cluster-resources-panel" : undefined}
      onClick={() => { p.setActiveTab(tab); p.clearSelection(); }}
      className={`px-2 py-1 rounded text-xs font-medium transition-colors ${
        p.activeTab === tab ? "bg-accent text-white" : "text-shell-text-tertiary hover:text-shell-text hover:bg-white/[0.06]"
      }`}
      aria-label={aria}
    >
      {label}
    </button>
  );

  return (
    <div className="flex flex-col min-[600px]:flex-row min-[600px]:items-center min-[600px]:justify-between gap-2 px-4 py-3 border-b border-white/5 shrink-0">
      <div className="flex items-center gap-2 min-w-0">
        <Network size={18} className="text-accent shrink-0" />
        <h1 className="text-sm font-semibold shrink-0">Cluster</h1>
        <div className="flex flex-nowrap items-center gap-0.5 overflow-x-auto min-w-0 max-w-full bg-white/[0.04] rounded-md border border-white/10 p-0.5">
          {tabBtn("nodes", "Nodes", "Show nodes")}
          {tabBtn("map", "Map", "Show capability map")}
          {tabBtn("resources", "Resources", "Show cluster resources", "tab")}
          {tabBtn("devices", "Devices", "Show devices")}
        </div>
        {p.activeTab === "nodes" && (
          <span className="text-xs text-shell-text-tertiary truncate">{p.workersCount} worker{p.workersCount === 1 ? "" : "s"}</span>
        )}
        {p.activeTab === "devices" && (
          <span className="text-xs text-shell-text-tertiary truncate">{p.devicesCount} device{p.devicesCount === 1 ? "" : "s"}</span>
        )}
        {p.activeTab === "resources" && (
          <span className="text-xs text-shell-text-tertiary truncate">{p.resourcesCount} resource{p.resourcesCount === 1 ? "" : "s"}</span>
        )}
        {p.activeTab === "map" && (
          <span className="text-xs text-shell-text-tertiary truncate">
            {p.capabilitiesCount} {p.capabilitiesCount === 1 ? "capability" : "capabilities"} across {p.nodesCount} node{p.nodesCount === 1 ? "" : "s"}
          </span>
        )}
      </div>
      <div className="flex items-center gap-1.5 shrink-0">
        {p.activeTab === "nodes" && (
          <Button variant="ghost" size="sm" onClick={p.onAddDevice} aria-label="Add a device" className="gap-1.5">
            <Plus size={14} />
            Add device
          </Button>
        )}
        {p.activeTab === "nodes" && (
          <>
            <label htmlFor="cluster-sort" className="sr-only">Sort by</label>
            <select
              id="cluster-sort"
              value={p.sortKey}
              onChange={(e) => p.setSortKey(e.target.value as "name" | "status" | "last_seen")}
              className="h-8 rounded-md border border-white/10 bg-shell-bg-deep px-2 text-xs text-shell-text focus-visible:outline-none focus-visible:border-accent/40 focus-visible:ring-2 focus-visible:ring-accent/20 transition-colors"
              aria-label="Sort workers"
            >
              <option value="name">Name</option>
              <option value="status">Status</option>
              <option value="last_seen">Last seen</option>
            </select>
          </>
        )}
        <Button
          variant="ghost"
          size="icon"
          onClick={p.onRefresh}
          aria-label={
            p.activeTab === "devices" ? "Refresh device list"
              : p.activeTab === "map" ? "Refresh capability map"
                : p.activeTab === "resources" ? "Refresh cluster resources"
                  : "Refresh worker list"
          }
        >
          <RefreshCw size={14} />
        </Button>
      </div>
    </div>
  );
}
