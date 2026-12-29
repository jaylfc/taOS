import { useState, useEffect, useCallback } from "react";
import { useRefreshOnFocus } from "@/hooks/use-refresh-on-focus";
import { useOnBackendRecovered } from "@/hooks/use-on-backend-recovered";
import { normalizeBackendName, type ClusterWorker } from "@/lib/cluster";
import type { ActivityData, LoadedModel, SchedulerStats, SchedulerTask } from "./types";

export function useActivityData() {
  const [data, setData] = useState<ActivityData | null>(null);
  const [loadedModels, setLoadedModels] = useState<LoadedModel[]>([]);
  const [schedulerStats, setSchedulerStats] = useState<SchedulerStats | null>(null);
  const [schedulerTasks, setSchedulerTasks] = useState<SchedulerTask[]>([]);
  const [clusterWorkers, setClusterWorkers] = useState<ClusterWorker[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const fetchData = useCallback(async () => {
    try {
      const [actRes, modRes, schedStatsRes, schedTasksRes] = await Promise.all([
        fetch("/api/activity", { headers: { Accept: "application/json" } }),
        fetch("/api/models/loaded", { headers: { Accept: "application/json" } }).catch(() => null),
        fetch("/api/scheduler/stats", { headers: { Accept: "application/json" } }).catch(() => null),
        fetch("/api/scheduler/tasks?limit=8", { headers: { Accept: "application/json" } }).catch(() => null),
      ]);
      if (actRes.ok) {
        const json = await actRes.json();
        setData(json);
        setError(null);
      }
      if (modRes && modRes.ok) {
        const json = await modRes.json();
        setLoadedModels(json.loaded ?? []);
      }
      if (schedStatsRes && schedStatsRes.ok) {
        setSchedulerStats(await schedStatsRes.json());
      }
      if (schedTasksRes && schedTasksRes.ok) {
        const json = await schedTasksRes.json();
        setSchedulerTasks(json.tasks ?? []);
      }
    } catch (e) {
      setError(e instanceof Error ? e.message : "Failed to load");
    }
    setLoading(false);
  }, []);

  const fetchCluster = useCallback(async () => {
    try {
      const res = await fetch("/api/cluster/workers", { headers: { Accept: "application/json" } });
      if (res.ok) {
        const json = await res.json();
        if (Array.isArray(json)) setClusterWorkers(json as ClusterWorker[]);
      }
    } catch {
      /* ignore — cluster is best-effort */
    }
  }, []);

  useEffect(() => {
    fetchData();
    const interval = setInterval(fetchData, 2000);
    return () => clearInterval(interval);
  }, [fetchData]);

  useRefreshOnFocus(fetchData);

  useEffect(() => {
    fetchCluster();
    const interval = setInterval(fetchCluster, 10_000);
    return () => clearInterval(interval);
  }, [fetchCluster]);

  // Refetch data when the backend recovers so a window that was stuck on
  // the initial loading state gets its data.
  useOnBackendRecovered(fetchData);
  useOnBackendRecovered(fetchCluster);

  // Union the controller's locally loaded models with whatever the
  // cluster workers report as *in memory right now* in their heartbeats.
  // Each entry is tagged with `host` so the widget can show "on
  // fedora-lxc-test" / "on controller". We prefer `loaded_models` (the
  // subset currently resident in NPU/GPU/CPU memory) over `models` (the
  // full catalog of pulled-but-idle models). If a worker's version
  // doesn't populate `loaded_models` yet, we show nothing for it rather
  // than falsely listing every downloaded model as loaded.
  const mergedLoadedModels: LoadedModel[] = [
    ...loadedModels.map((m) => ({ ...m, host: m.host ?? "controller" })),
    ...clusterWorkers.flatMap((w) => {
      const out: LoadedModel[] = [];
      for (const b of w.backends ?? []) {
        const backendName = normalizeBackendName(b.name ?? b.type ?? "backend");
        const activeList = (b as { loaded_models?: unknown }).loaded_models;
        const models = Array.isArray(activeList) ? activeList : [];
        for (const model of models) {
          // Worker backend models can be plain strings or objects.
          // Normalise both shapes.
          if (typeof model === "string") {
            out.push({
              name: model,
              backend: backendName,
              purpose: "",
              host: w.name,
            });
          } else if (model && typeof model === "object") {
            const m = model as Record<string, unknown>;
            out.push({
              name: String(m["name"] ?? m["id"] ?? "model"),
              backend: backendName,
              purpose: String(m["purpose"] ?? m["capability"] ?? ""),
              size_mb: typeof m["size_mb"] === "number" ? (m["size_mb"] as number) : null,
              vram_mb: typeof m["vram_mb"] === "number" ? (m["vram_mb"] as number) : null,
              ram_mb: typeof m["ram_mb"] === "number" ? (m["ram_mb"] as number) : null,
              host: w.name,
            });
          }
        }
      }
      return out;
    }),
  ];

  return {
    data, loading, error, mergedLoadedModels, schedulerStats, schedulerTasks,
    clusterWorkers, fetchData, fetchCluster,
  };
}
