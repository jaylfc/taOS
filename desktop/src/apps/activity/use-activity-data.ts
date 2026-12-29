import { useState, useEffect, useCallback, useRef } from "react";
import { useRefreshOnFocus } from "@/hooks/use-refresh-on-focus";
import { useOnBackendRecovered } from "@/hooks/use-on-backend-recovered";
import type { ClusterWorker } from "@/lib/cluster";
import { addSample } from "./history";
import { mergeLoaded } from "./loaded-models";
import type { ActivityData, Failure, History, LoadedModel, SchedulerStats, SchedulerTask } from "./types";

const JSON_GET = { headers: { Accept: "application/json" } };

/** The body, or null when there is none to read: one bad answer must not cost
 *  the good ones. */
async function body(res: Response | null) {
  if (!res?.ok) return null;
  try {
    return await res.json();
  } catch {
    return null;
  }
}

/** The route answers {} for a probe that failed: read that as nothing. */
const listsOnly = (d: ActivityData): ActivityData => ({
  ...d,
  network: Array.isArray(d.network) ? d.network : [],
  zram: Array.isArray(d.zram) ? d.zram : [],
});

function failureFor(status: number): Failure {
  if (status === 401) return { kind: "refused", message: "Sign in again to see activity." };
  if (status === 403) return { kind: "refused", message: "This account may not see activity." };
  return { kind: "other", message: `The controller answered with an error (${status}).` };
}

/** All of the app's polling, once. The pages only show what is here. */
export function useActivityData() {
  const [data, setData] = useState<ActivityData | null>(null);
  const [history, setHistory] = useState<History>({});
  const [local, setLocal] = useState<LoadedModel[] | null>(null);
  const [localFailed, setLocalFailed] = useState(false);
  const [scheduler, setScheduler] = useState<SchedulerStats | null>(null);
  const [noScheduler, setNoScheduler] = useState(false);
  const [tasks, setTasks] = useState<SchedulerTask[]>([]);
  const [workers, setWorkers] = useState<ClusterWorker[] | null>(null);
  const [workersFailed, setWorkersFailed] = useState(false);
  const [loading, setLoading] = useState(true);
  const [failure, setFailure] = useState<Failure | null>(null);
  // an answer older than one already shown is dropped
  const asked = useRef({ data: 0, workers: 0 });
  const shown = useRef({ data: 0, workers: 0 });

  const fetchData = useCallback(async () => {
    const turn = ++asked.current.data;
    const late = () => turn < shown.current.data;
    let unreachable = false;
    try {
      const [actRes, modRes, statsRes, tasksRes] = await Promise.all([
        // fetch rejects when nothing answered: only this is "offline"
        fetch("/api/activity", JSON_GET).catch((e: unknown) => {
          unreachable = e instanceof TypeError;
          throw e;
        }),
        fetch("/api/models/loaded", JSON_GET).catch(() => null),
        fetch("/api/scheduler/stats", JSON_GET).catch(() => null),
        fetch("/api/scheduler/tasks?limit=8", JSON_GET).catch(() => null),
      ]);
      const activity = actRes.ok ? listsOnly((await actRes.json()) as ActivityData) : null;
      const loaded = (await body(modRes))?.loaded;
      const stats = (await body(statsRes)) as SchedulerStats | null;
      const recent = await body(tasksRes);
      if (late()) return;
      shown.current.data = turn;
      if (activity) {
        setData(activity);
        setHistory((h) => addSample(h, activity));
        setFailure(null);
      } else {
        setFailure(failureFor(actRes.status));
      }
      // a failed read keeps the last list and is said so
      const heard = Array.isArray(loaded);
      if (heard) setLocal(loaded);
      setLocalFailed(!heard);
      if (stats) setScheduler(stats);
      if (statsRes) setNoScheduler(statsRes.status === 503);
      if (recent) setTasks(recent.tasks ?? []);
    } catch (e) {
      if (late()) return;
      shown.current.data = turn;
      setFailure(unreachable
        ? { kind: "offline", message: "Check that it is switched on and on this network." }
        : { kind: "other", message: e instanceof Error ? e.message : "Failed to load" });
    }
    setLoading(false);
  }, []);

  const fetchCluster = useCallback(async () => {
    const turn = ++asked.current.workers;
    let list: ClusterWorker[] | null = null;
    try {
      const res = await fetch("/api/cluster/workers", JSON_GET);
      const rows = await body(res);
      if (Array.isArray(rows)) list = rows as ClusterWorker[];
    } catch {
      list = null;
    }
    if (turn < shown.current.workers) return;
    shown.current.workers = turn;
    // a failed read keeps the last list and is said so
    if (list) setWorkers(list);
    setWorkersFailed(!list);
  }, []);

  useEffect(() => {
    void fetchData();
    const interval = setInterval(fetchData, 2000);
    return () => clearInterval(interval);
  }, [fetchData]);

  useRefreshOnFocus(fetchData);

  useEffect(() => {
    void fetchCluster();
    const interval = setInterval(fetchCluster, 10_000);
    return () => clearInterval(interval);
  }, [fetchCluster]);

  // a window stuck on its first load gets its data when the backend returns
  useOnBackendRecovered(fetchData);
  useOnBackendRecovered(fetchCluster);

  const merged = mergeLoaded(local ?? [], workers ?? []);
  const unheard = local === null || workers === null;

  return {
    data, history, loading, failure,
    /** null when a source has not answered and the other has none: unknown is not "none". */
    models: unheard && !merged.length ? null : merged,
    /** The list is built from both: it is old when either could not be read. */
    modelsFailed: localFailed || workersFailed,
    scheduler, noScheduler, tasks, workers, workersFailed, fetchData, fetchCluster,
  };
}

export type Activity = ReturnType<typeof useActivityData>;
