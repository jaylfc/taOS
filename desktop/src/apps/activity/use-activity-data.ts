import { useState, useEffect, useCallback, useRef } from "react";
import { useLatest } from "@/hooks/use-overlap";
import { useRefreshOnFocus } from "@/hooks/use-refresh-on-focus";
import { useOnBackendRecovered } from "@/hooks/use-on-backend-recovered";
import type { ClusterWorker } from "@/lib/cluster";
import { addSample } from "./history";
import { mergeLoaded } from "./loaded-models";
import type { ActivityData, ActivityDevice, Failure, History, LoadedModel, SchedulerStats, SchedulerTask } from "./types";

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

/** How long a read beside the controller's readings may take. */
// (/api/models/loaded asks each backend in turn, five seconds each)
const SIDE_TIMEOUT_MS = 30_000;

/** One read of its own, never two at a time and none for ever: a hung one must
 *  neither hold back another nor use up the browser's connections. */
function useSide<T>(url: () => string, pick: (body: unknown) => T | undefined, heard: (value: T | undefined, status: number) => void) {
  const busy = useRef(false);
  const latest = useRef({ url, pick, heard });
  latest.current = { url, pick, heard };
  return useCallback(async () => {
    if (busy.current) return;
    busy.current = true;
    const stop = new AbortController();
    const timer = setTimeout(() => stop.abort(), SIDE_TIMEOUT_MS);
    let status = 0;
    let value: T | undefined;
    try {
      const res = await fetch(latest.current.url(), { ...JSON_GET, signal: stop.signal });
      status = res.status;
      value = latest.current.pick(await body(res));
    } catch { /* no answer */ }
    clearTimeout(timer);
    busy.current = false;
    latest.current.heard(value, status);
  }, []);
}

const tasksIn = (b: unknown) => {
  const list = (b as { tasks?: unknown } | null)?.tasks;
  return Array.isArray(list) ? (list as SchedulerTask[]) : undefined;
};
const runningIn = (tasks: SchedulerTask[]) => tasks.filter((t) => t.status === "running").length;

/** The newest jobs. One still running may be older than all of those: the route
 *  has no filter for it, so the whole list is asked for when some are missing. */
function useTasks(active: { current: number }) {
  const [tasks, setTasks] = useState<SchedulerTask[]>([]);
  const [tasksFailed, setFailed] = useState(false);
  const wide = useRef(false);
  const read = useSide(
    () => `/api/scheduler/tasks?limit=${wide.current ? 500 : 8}`,
    tasksIn,
    (list, status) => {
      // no scheduler, no jobs
      if (status === 503) setTasks([]);
      setFailed(!list && status !== 503);
      if (!list) return;
      // missing from the newest eight, however long a list this is
      const missing = active.current > runningIn(list.slice(0, 8));
      const again = missing && !wide.current;
      wide.current = missing;
      if (again) void read();
      else setTasks(list);
    },
  );
  return { tasks, tasksFailed, read };
}

/** The other machines of the cluster. An older controller has no such route:
 *  then there are none, and that is no fault. */
function useOthers() {
  const [others, setOthers] = useState<ActivityDevice[]>([]);
  const [othersFailed, setFailed] = useState(false);
  const [isAdmin, setIsAdmin] = useState(false);
  const read = useSide(
    () => "/api/activity/devices",
    (b) => {
      const list = (b as { devices?: unknown } | null)?.devices;
      return Array.isArray(list) ? (list as ActivityDevice[]) : undefined;
    },
    (list, status) => {
      setFailed(!list && status !== 404);
      if (list) setOthers(list.filter((d) => d.role !== "controller"));
      else if (status === 404) setOthers([]);
    },
  );
  useEffect(() => {
    const seen = () => { if (!document.hidden) void read(); };
    seen();
    const interval = setInterval(seen, 5000);
    document.addEventListener("visibilitychange", seen);
    return () => {
      clearInterval(interval);
      document.removeEventListener("visibilitychange", seen);
    };
  }, [read]);
  useEffect(() => {
    let gone = false;
    void (async () => {
      try {
        const me = await body(await fetch("/auth/me", { credentials: "include" }));
        if (!gone) setIsAdmin(me?.user?.is_admin === true);
      } catch { /* not known: nothing is said that only an administrator can act on */ }
    })();
    return () => { gone = true; };
  }, []);
  return { others, othersFailed, isAdmin, readOthers: read };
}

/** All of the app's polling, once. The pages only show what is here. */
export function useActivityData() {
  const { others, othersFailed, isAdmin, readOthers } = useOthers();
  const [data, setData] = useState<ActivityData | null>(null);
  const [history, setHistory] = useState<History>({});
  const [local, setLocal] = useState<LoadedModel[] | null>(null);
  const [localFailed, setLocalFailed] = useState(false);
  const [scheduler, setScheduler] = useState<SchedulerStats | null>(null);
  const [noScheduler, setNoScheduler] = useState(false);
  const [statsFailed, setStatsFailed] = useState(false);
  const [workers, setWorkers] = useState<ClusterWorker[] | null>(null);
  const [workersFailed, setWorkersFailed] = useState(false);
  const [loading, setLoading] = useState(true);
  const [failure, setFailure] = useState<Failure | null>(null);
  // an answer older than one already shown is dropped; a failure is not one
  const take = useLatest();
  const active = useRef(0);

  const readLoaded = useSide(
    () => "/api/models/loaded",
    (b) => {
      const list = (b as { loaded?: unknown } | null)?.loaded;
      return Array.isArray(list) ? (list as LoadedModel[]) : undefined;
    },
    (list) => {
      // a failed read keeps the last list and is said so
      if (list) setLocal(list);
      setLocalFailed(!list);
    },
  );
  const readStats = useSide(
    () => "/api/scheduler/stats",
    (b) => (b ? (b as SchedulerStats) : undefined),
    (stats, status) => {
      const gone = status === 503;
      setNoScheduler(gone);
      setStatsFailed(!stats && !gone);
      if (stats) active.current = stats.active;
      if (stats || gone) setScheduler(stats ?? null);
    },
  );
  const { tasks, tasksFailed, read: readTasks } = useTasks(active);

  const readActivity = useCallback(async () => {
    const newest = take("data");
    let unreachable = false;
    try {
      // fetch rejects when nothing answered: only this is "offline"
      const res = await fetch("/api/activity", JSON_GET).catch((e: unknown) => {
        unreachable = e instanceof TypeError;
        throw e;
      });
      const activity = res.ok ? listsOnly((await res.json()) as ActivityData) : null;
      if (!newest(!!activity)) return;
      if (activity) {
        setData(activity);
        setHistory((h) => addSample(h, activity));
        setFailure(null);
      } else {
        setFailure(failureFor(res.status));
      }
    } catch (e) {
      if (!newest(false)) return;
      setFailure(unreachable
        ? { kind: "offline", message: "Check that it is switched on and on this network." }
        : { kind: "other", message: e instanceof Error ? e.message : "Failed to load" });
    }
    setLoading(false);
  }, [take]);

  const fetchData = useCallback(async () => {
    void readLoaded();
    void readStats();
    void readTasks();
    await readActivity();
  }, [readActivity, readLoaded, readStats, readTasks]);

  const fetchCluster = useCallback(async () => {
    const newest = take("workers");
    let list: ClusterWorker[] | null = null;
    try {
      const res = await fetch("/api/cluster/workers", JSON_GET);
      const rows = await body(res);
      if (Array.isArray(rows)) list = rows as ClusterWorker[];
    } catch {
      list = null;
    }
    if (!newest(!!list)) return;
    // a failed read keeps the last list and is said so
    if (list) setWorkers(list);
    setWorkersFailed(!list);
  }, [take]);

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
    others, othersFailed, isAdmin, readOthers,
    scheduler, noScheduler, tasks, workers, workersFailed, fetchData, fetchCluster,
    /** The job counts or the job list could not be read again. */
    jobsFailed: statsFailed || tasksFailed,
  };
}

export type Activity = ReturnType<typeof useActivityData>;
