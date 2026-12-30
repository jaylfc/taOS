import { useCallback, useEffect, useRef, useState } from "react";

export const UPDATES_PLAN_CHANGED = "taos:updates-plan-changed";

export type DeviceState =
  | "waiting"
  | "finishing its work"
  | "updating"
  | "checking"
  | "done"
  | "waits until it is on"
  | "waits for a person"
  | "failed"
  | "left out";

export interface PlanDevice {
  device: string;
  name: string;
  kind: "controller" | "worker";
  state: DeviceState;
  reason: string;
  running: string | null;
  running_date: string | null;
  attempt: number;
  started_at: number | null;
  done_at: number | null;
  went_back: boolean | null;
}

export interface PlanTarget {
  commit: string;
  branch: string;
  taosmd_commit: string | null;
  date?: string | null;
}

export interface UpdatePlan {
  id: string;
  scope: string;
  status: "running" | "paused" | "waiting" | "done" | "stopped";
  reason: string;
  stopping: boolean;
  started_by: string;
  created_at: number;
  finished_at: number | null;
  target: PlanTarget;
  devices: PlanDevice[];
  not_paired: string[];
}

export interface PreviewDevice {
  device: string;
  name: string;
  kind: "controller" | "worker";
  running: string | null;
  running_date: string | null;
  needed: boolean | null;
}

export interface PlanPreview {
  target: PlanTarget;
  devices: PreviewDevice[];
  not_paired: string[];
  error?: string;
  code?: string;
}

interface PlanResponse {
  plan: UpdatePlan | null;
  active: boolean;
  preview: PlanPreview | null;
}

type Phase = "loading" | "unavailable" | "ready" | "restarting" | "lost";

async function readJson(res: Response) {
  return res.json().catch(() => ({}));
}

export function useUpdatePlan() {
  const [data, setData] = useState<PlanResponse | null>(null);
  const [phase, setPhase] = useState<Phase>("loading");
  const [actionError, setActionError] = useState<string | null>(null);
  const [confirmOld, setConfirmOld] = useState(false);
  const [oldMessage, setOldMessage] = useState<string | null>(null);
  const busy = useRef(false);
  const [busyNow, setBusyNow] = useState(false);
  const lostSince = useRef<number | null>(null);
  const dataRef = useRef<PlanResponse | null>(null);
  const mounted = useRef(true);

  const commit = useCallback((next: PlanResponse) => {
    dataRef.current = next;
    setData(next);
  }, []);

  const load = useCallback(async (silent = false) => {
    if (!silent) lostSince.current = null;
    try {
      const res = await fetch("/api/updates/plan");
      if (!mounted.current) return;
      if (res.status === 404) {
        setPhase("unavailable");
        return;
      }
      if (!res.ok) {
        // non-404 failure: if we had data, treat as restart/loss; else unavailable
        if (dataRef.current?.plan || dataRef.current?.preview) {
          if (lostSince.current === null) lostSince.current = Date.now();
          setPhase(Date.now() - (lostSince.current ?? Date.now()) > 5 * 60 * 1000 ? "lost" : "restarting");
        } else if (!silent) {
          setPhase("unavailable");
        }
        return;
      }
      const body = (await readJson(res)) as PlanResponse;
      if (!mounted.current) return;
      lostSince.current = null;
      commit(body);
      setPhase("ready");
    } catch {
      if (!mounted.current) return;
      if (dataRef.current?.plan || dataRef.current?.preview) {
        if (lostSince.current === null) lostSince.current = Date.now();
        setPhase(Date.now() - (lostSince.current ?? Date.now()) > 5 * 60 * 1000 ? "lost" : "restarting");
      } else if (!silent) {
        setPhase("unavailable");
      }
    }
  }, [commit]);

  useEffect(() => {
    mounted.current = true;
    void load();
    return () => {
      mounted.current = false;
    };
  }, [load]);

  // Refresh when the server announces a change.
  useEffect(() => {
    const onChange = () => void load(true);
    window.addEventListener(UPDATES_PLAN_CHANGED, onChange);
    return () => window.removeEventListener(UPDATES_PLAN_CHANGED, onChange);
  }, [load]);

  // Poll every 5s while active, every 3s while restarting, not when none.
  useEffect(() => {
    const active = data?.active;
    const ms = phase === "restarting" ? 3000 : active ? 5000 : 0;
    if (!ms) return;
    const id = window.setInterval(() => void load(true), ms);
    return () => window.clearInterval(id);
  }, [data?.active, phase, load]);

  const run = useCallback(async (fn: () => Promise<Response>) => {
    if (busy.current) return;
    busy.current = true;
    setBusyNow(true);
    setActionError(null);
    try {
      const res = await fn();
      const body = await readJson(res);
      if (!res.ok) {
        if (body?.code !== "old_workers_not_served") {
          setActionError(typeof body?.error === "string" ? body.error : "Something went wrong.");
        }
        return body;
      }
      if (body && body.plan) {
        const next: PlanResponse = {
          plan: body.plan,
          active: ["running", "paused", "waiting"].includes(body.plan.status),
          preview: ["running", "paused", "waiting"].includes(body.plan.status) ? null : dataRef.current?.preview ?? null,
        };
        commit(next);
        if (!next.active) void load(true);
      } else {
        void load(true);
      }
      return body;
    } catch {
      if (dataRef.current?.plan) {
        if (lostSince.current === null) lostSince.current = Date.now();
        setPhase("restarting");
      } else {
        setActionError("Could not reach the controller.");
      }
    } finally {
      busy.current = false;
      setBusyNow(false);
    }
  }, [commit, load]);

  const start = useCallback((acceptOld = false) => run(() => fetch("/api/updates/plan", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ accept_old_workers_not_served: acceptOld }),
  })), [run]);

  const askStart = useCallback(async () => {
    const body = await start(false);
    if (body?.code === "old_workers_not_served") {
      setOldMessage(typeof body?.error === "string" ? body.error : null);
      setConfirmOld(true);
    }
  }, [start]);

  const confirmStart = useCallback(async () => {
    setConfirmOld(false);
    await start(true);
  }, [start]);

  const retry = useCallback((device?: string) => run(() => fetch("/api/updates/plan/retry", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(device ? { device } : {}),
  })), [run]);

  const leaveOut = useCallback((device: string) => run(() => fetch("/api/updates/plan/leave-out", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ device }),
  })), [run]);

  const stop = useCallback(() => run(() => fetch("/api/updates/plan/stop", { method: "POST" })), [run]);

  return {
    data, phase, busy: busyNow, actionError, confirmOld, setConfirmOld, oldMessage,
    load, askStart, confirmStart, start, retry, leaveOut, stop,
  };
}
