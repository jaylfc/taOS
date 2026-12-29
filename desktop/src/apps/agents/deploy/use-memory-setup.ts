import { useCallback, useEffect, useRef, useState } from "react";

/** After these the controller says nothing new about a set-up. */
const ENDED = ["done", "failed", "deferred"];
/** Polls in a row that may fail before the person is told. */
const PATIENCE = 3;

/** One memory set-up: ask for it, follow it, and keep it as the default once
 *  it is done. It lives with the wizard, so it goes on when the step is left.
 *  A deferred set-up is not saved here: the controller writes that one itself. */
export function useMemorySetup(deviceId: string | null, tierId: string | null, skipModels: boolean) {
  const [taskId, setTaskId] = useState<string | null>(null);
  const [state, setState] = useState("pending");
  const [msg, setMsg] = useState("");
  const [error, setError] = useState<string | null>(null);
  const [misses, setMisses] = useState(0);
  const asked = useRef<{ device_id: string; tier_id: string } | null>(null);
  /** A second press before the controller has answered must not start another. */
  const asking = useRef(false);
  const ended = ENDED.includes(state);

  const reset = useCallback(() => {
    setTaskId(null);
    setState("pending");
    setMsg("");
    setError(null);
    setMisses(0);
  }, []);

  useEffect(() => {
    if (!taskId || ended) return;
    let current = true;
    const timer = setInterval(async () => {
      try {
        const r = await fetch(`/api/taosmd/setup/${taskId}`, { headers: { Accept: "application/json" } });
        if (!current) return;
        if (r.status === 404) {
          setState("failed");
          setError("The controller no longer knows this set-up. It may have restarted.");
          return;
        }
        if (!r.ok) throw new Error(String(r.status));
        const data = await r.json();
        if (!current) return;
        setMisses(0);
        setState(data.state ?? "pending");
        setMsg(data.message ?? "");
        setError(data.error ?? null);
        if (data.state === "done" && asked.current) {
          const body = JSON.stringify(asked.current);
          asked.current = null;
          fetch("/api/taosmd/default", { method: "PUT", headers: { "Content-Type": "application/json" }, body }).catch(
            () => {},
          );
        }
      } catch {
        if (current) setMisses((n) => n + 1);
      }
    }, 2000);
    return () => {
      current = false;
      clearInterval(timer);
    };
  }, [taskId, ended]);

  async function start() {
    if (!deviceId || !tierId || asking.current) return;
    asking.current = true;
    reset();
    setMsg("Queued…");
    const refused = (why: string) => {
      setState("failed");
      setMsg("The set-up could not be started.");
      setError(why);
    };
    try {
      const r = await fetch("/api/taosmd/setup", {
        method: "POST",
        headers: { "Content-Type": "application/json", Accept: "application/json" },
        body: JSON.stringify({ device_id: deviceId, tier: tierId, skip_models: skipModels }),
      });
      if (!r.ok) {
        const body = await r.json().catch(() => null);
        const why = [body?.error, body?.detail].find((v) => typeof v === "string" && v);
        refused(why ?? `The controller answered ${r.status}.`);
        return;
      }
      const { task_id } = await r.json();
      asked.current = { device_id: deviceId, tier_id: tierId };
      setTaskId(task_id);
    } catch {
      refused("The controller could not be reached.");
    } finally {
      asking.current = false;
    }
  }

  const lost = !ended && misses >= PATIENCE;
  return { taskId, state, msg, error, lost, running: taskId !== null && !ended, start, reset };
}
