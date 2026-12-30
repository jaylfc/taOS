import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import type { ClusterWorker, ClusterDevice, ClusterMap, ClusterResources, WorkerStatus } from "@/lib/cluster";
import { workerStatus } from "@/lib/cluster";
import { useRefreshOnFocus } from "@/hooks/use-refresh-on-focus";
import { useDevicesChanged } from "@/components/DeviceRights";
import type { OptimiserSuggestion } from "../ClusterApp.suggestions";

type SortKey = "name" | "status" | "last_seen";
export type Tab = "nodes" | "map" | "resources" | "devices";

const STATUS_ORDER: Record<WorkerStatus, number> = { online: 0, stale: 1, offline: 2, unknown: 3 };

export function useCluster(
  activeTab: Tab,
  setConfirmDialog: (v: { title: string; message: string; onConfirm: () => void } | null) => void,
) {
  const [workers, setWorkers] = useState<ClusterWorker[]>([]);
  const [selected, setSelected] = useState<string | null>(null);
  const [devices, setDevices] = useState<ClusterDevice[]>([]);
  const [selectedDevice, setSelectedDevice] = useState<string | null>(null);
  const [sortKey, setSortKey] = useState<SortKey>("name");
  const [loading, setLoading] = useState(true);
  const [devicesLoading, setDevicesLoading] = useState(false);
  const [workersError, setWorkersError] = useState<string | null>(null);
  const [devicesError, setDevicesError] = useState<string | null>(null);
  const [clusterMap, setClusterMap] = useState<ClusterMap | null>(null);
  const [selectedCapability, setSelectedCapability] = useState<string | null>(null);
  const [mapLoading, setMapLoading] = useState(false);
  const [mapError, setMapError] = useState<string | null>(null);
  const [clusterResources, setClusterResources] = useState<ClusterResources | null>(null);
  const [resourcesLoading, setResourcesLoading] = useState(false);
  const [resourcesError, setResourcesError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [toast, setToast] = useState<string | null>(null);
  const [optimiseResult, setOptimiseResult] = useState<{ suggestions: Array<OptimiserSuggestion>; summary: string } | null>(null);
  // True after somebody went back: a refresh must not open the first entry again.
  const userNavigatedBack = useRef(false);
  // Opening a tab, coming back to the window and the refresh button can overlap:
  // an older answer must not replace a newer one.
  const mapRequestId = useRef(0);
  const resourcesRequestId = useRef(0);

  const showToast = useCallback((msg: string) => { setToast(msg); window.setTimeout(() => setToast(null), 3000); }, []);

  const fetchWorkers = useCallback(async () => {
    try {
      const res = await fetch("/api/cluster/workers", { headers: { Accept: "application/json" } });
      if (res.ok) {
        const json = await res.json();
        if (Array.isArray(json)) {
          setWorkers(json as ClusterWorker[]);
          setWorkersError(null);
          setSelected((cur) => { if (cur && json.some((w: ClusterWorker) => w.name === cur)) return cur; if (userNavigatedBack.current) return null; return json.length > 0 ? (json[0] as ClusterWorker).name : null; });
        }
      } else { setWorkersError(`Could not refresh nodes (${res.status})`); }
    } catch { setWorkersError("Controller unreachable. Showing the last known list."); }
    setLoading(false);
  }, []);

  useEffect(() => { fetchWorkers(); const interval = setInterval(fetchWorkers, 10_000); return () => clearInterval(interval); }, [fetchWorkers]);

  const fetchDevices = useCallback(async () => {
    setDevicesLoading(true);
    try {
      const res = await fetch("/api/devices", { headers: { Accept: "application/json" } });
      if (res.ok) {
        const json = await res.json();
        if (Array.isArray(json.items)) {
          setDevices(json.items as ClusterDevice[]);
          setDevicesError(null);
          setSelectedDevice((cur) => { if (cur && json.items.some((d: ClusterDevice) => d.device_id === cur)) return cur; if (userNavigatedBack.current) return null; return json.items.length > 0 ? json.items[0].device_id : null; });
        }
      } else { setDevicesError(`Could not refresh nodes (${res.status})`); }
    } catch { setDevicesError("Controller unreachable. Showing the last known list."); }
    setDevicesLoading(false);
  }, []);
  useDevicesChanged(fetchDevices);

  const fetchMap = useCallback(async () => {
    const requestId = ++mapRequestId.current;
    setMapLoading(true);
    try {
      const res = await fetch("/api/cluster/map", { headers: { Accept: "application/json" } });
      if (requestId !== mapRequestId.current) return;
      if (!res.ok) { setMapError(res.status === 403 ? "Admin session required to view the cluster map." : `Could not load the capability map (${res.status}).`); return; }
      const json = (await res.json()) as ClusterMap;
      if (requestId !== mapRequestId.current) return;
      if (json && Array.isArray(json.nodes) && Array.isArray(json.capabilities)) { setClusterMap(json); setMapError(null); setSelectedCapability((cur: string | null) => (cur && json.capabilities.some((c) => c.capability === cur) ? cur : null)); }
      else { setMapError("Unexpected capability map response."); }
    } catch { if (requestId !== mapRequestId.current) return; setMapError("Could not load the capability map."); }
    finally { if (requestId === mapRequestId.current) setMapLoading(false); }
  }, []);

  const fetchResources = useCallback(async () => {
    const requestId = ++resourcesRequestId.current;
    setResourcesLoading(true);
    try {
      const res = await fetch("/api/cluster/resources", { headers: { Accept: "application/json" } });
      if (requestId !== resourcesRequestId.current) return;
      if (!res.ok) { setResourcesError(res.status === 403 ? "Admin session required to view cluster resources." : `Could not load cluster resources (${res.status}).`); return; }
      const json = (await res.json()) as ClusterResources;
      if (requestId !== resourcesRequestId.current) return;
      if (json && Array.isArray(json.resources) && Array.isArray(json.errors)) { setClusterResources(json); setResourcesError(null); }
      else { setResourcesError("Unexpected cluster resources response."); }
    } catch { if (requestId !== resourcesRequestId.current) return; setResourcesError("Could not load cluster resources."); }
    finally { if (requestId === resourcesRequestId.current) setResourcesLoading(false); }
  }, []);

  useEffect(() => {
    if (activeTab === "devices") fetchDevices();
    else if (activeTab === "map") fetchMap();
    else if (activeTab === "resources") fetchResources();
    else fetchWorkers();
  }, [activeTab, fetchDevices, fetchMap, fetchResources, fetchWorkers]);

  useRefreshOnFocus(activeTab === "devices" ? fetchDevices : activeTab === "map" ? fetchMap : activeTab === "resources" ? fetchResources : fetchWorkers, 1000);

  const sortedWorkers = useMemo(() => {
    const list = [...workers];
    list.sort((a, b) => {
      if (sortKey === "name") return a.name.localeCompare(b.name);
      if (sortKey === "status") return STATUS_ORDER[workerStatus(a)] - STATUS_ORDER[workerStatus(b)];
      return (b.last_heartbeat ?? 0) - (a.last_heartbeat ?? 0);
    });
    return list;
  }, [workers, sortKey]);
  const selectedWorker = useMemo(() => sortedWorkers.find((w) => w.name === selected) ?? null, [sortedWorkers, selected]);

  const handleDeregister = useCallback(async (name: string) => {
    if (!window.confirm(`Deregister worker "${name}"? The worker can re-register via heartbeat.`)) return;
    setBusy(true);
    try {
      const res = await fetch(`/api/cluster/workers/${encodeURIComponent(name)}`, { method: "DELETE", headers: { Accept: "application/json" } });
      if (!res.ok) { let msg = `Deregister failed (${res.status})`; try { const err = await res.json(); if (err?.error) msg = String(err.error); } catch { /* ignore */ } showToast(msg); }
      else { showToast(`Worker "${name}" deregistered`); await fetchWorkers(); }
    } catch (e) { showToast(e instanceof Error ? e.message : "Network error"); }
    setBusy(false);
  }, [fetchWorkers, showToast]);

  const handleOptimise = useCallback(async () => {
    setBusy(true); setOptimiseResult(null);
    try {
      const res = await fetch("/api/cluster/optimise", { headers: { Accept: "application/json" } });
      if (res.ok) { const json = await res.json(); setOptimiseResult(json); showToast("Optimiser run complete"); } else showToast(`Optimiser failed (${res.status})`);
    } catch (e) { showToast(e instanceof Error ? e.message : "Network error"); }
    setBusy(false);
  }, [showToast]);

  /** One action on a node or a device: says how it went, then reads the list again. */
  const change = useCallback(async (url: string, method: "POST" | "DELETE", verb: string, done: string, refresh: () => void) => {
    setBusy(true);
    try {
      const res = await fetch(url, { method });
      if (res.ok) {
        showToast(done);
        refresh();
      } else {
        const j = await res.json().catch(() => ({}));
        showToast(j.error ? `${verb} failed: ${j.error}` : `${verb} failed (${res.status})`);
      }
    } catch (e) {
      showToast(e instanceof Error ? e.message : "Network error");
    }
    setBusy(false);
  }, [showToast]);

  const nodeUrl = (name: string) => `/api/cluster/workers/${encodeURIComponent(name)}`;
  const deviceUrl = (d: ClusterDevice) => `/api/devices/${encodeURIComponent(d.device_id)}`;

  const handleNodeRevoke = (name: string) => change(`${nodeUrl(name)}/revoke`, "POST", "Revoke", `Node "${name}" revoked`, fetchWorkers);
  const handleNodeBlock = (name: string) => change(`${nodeUrl(name)}/block`, "POST", "Block", `Node "${name}" blocked`, fetchWorkers);
  const handleNodeUnblock = (name: string) => change(`${nodeUrl(name)}/unblock`, "POST", "Unblock", `Node "${name}" unblocked`, fetchWorkers);
  const handleDeviceBlock = (d: ClusterDevice) => change(`${deviceUrl(d)}/block`, "POST", "Block", "Device blocked", fetchDevices);
  const handleDeviceUnblock = (d: ClusterDevice) => change(`${deviceUrl(d)}/unblock`, "POST", "Unblock", "Device unblocked", fetchDevices);
  const handleDeviceRevoke = (d: ClusterDevice) => setConfirmDialog({
    title: `Revoke ${d.display_name || d.device_id}?`,
    message: "This signs the device out. Nothing already approved is cancelled.",
    onConfirm: async () => {
      await change(deviceUrl(d), "DELETE", "Revoke", "Device revoked", fetchDevices);
      setConfirmDialog(null);
    },
  });

  const handleDrain = useCallback(async (name: string, draining: boolean) => {
    const verb = draining ? "Cancel drain" : "Drain";
    if (!window.confirm(draining ? `Cancel drain ${name}? New tasks will be routed to the worker again.` : `Drain ${name}? No new tasks will be routed; running tasks finish.`)) return;
    setBusy(true);
    try {
      const res = await fetch(`/api/cluster/workers/${encodeURIComponent(name)}/${draining ? "cancel-drain" : "drain"}`, { method: "POST", headers: { "Content-Type": "application/json", Accept: "application/json" }, ...(draining ? {} : { body: JSON.stringify({ graceful: true }) }) });
      if (res.ok) { showToast(draining ? `Drain cancelled for "${name}"` : `Worker "${name}" is draining`); await fetchWorkers(); }
      else { let msg = `${verb} failed (${res.status})`; try { const err = await res.json(); if (err?.error) msg = String(err.error); else if (err?.status) msg = String(err.status); } catch { /* ignore */ } showToast(msg); }
    } catch (e) { showToast(e instanceof Error ? e.message : "Network error"); }
    setBusy(false);
  }, [fetchWorkers, showToast]);

  return {
    workers, selected, setSelected, devices, selectedDevice, setSelectedDevice,
    sortKey, setSortKey, loading, devicesLoading, workersError, devicesError,
    clusterMap, selectedCapability, setSelectedCapability, mapLoading, mapError,
    clusterResources, resourcesLoading, resourcesError, busy, toast, setToast,
    optimiseResult, setOptimiseResult, userNavigatedBack, showToast,
    fetchWorkers, fetchDevices, fetchMap, fetchResources, sortedWorkers, selectedWorker,
    handleDeregister, handleOptimise, handleNodeRevoke, handleNodeBlock,
    handleNodeUnblock, handleDeviceRevoke, handleDeviceBlock, handleDeviceUnblock, handleDrain,
  };
}
