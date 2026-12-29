import { useEffect, useState } from "react";

type Access = { name: string; ready: boolean; reason: string };

/** One line on a worker: whether taOS can run agents there, or why not. */
export function AgentAccessLine({ workerName }: { workerName: string }) {
  const [access, setAccess] = useState<Access | null>(null);

  useEffect(() => {
    let live = true;
    setAccess(null);
    (async () => {
      let next: Access = { name: workerName, ready: false, reason: "the controller could not check this worker" };
      try {
        const res = await fetch(`/api/cluster/workers/${encodeURIComponent(workerName)}/agent-access`, {
          headers: { Accept: "application/json" },
        });
        const body = res.ok ? await res.json() : null;
        if (body && typeof body.ready === "boolean") {
          next = { name: workerName, ready: body.ready, reason: String(body.reason ?? "") };
        }
      } catch {
        // keep the "could not check" answer
      }
      if (live) setAccess(next);
    })();
    return () => {
      live = false;
    };
  }, [workerName]);

  if (!access || access.name !== workerName) return null;
  return (
    <p
      role="status"
      className={`text-xs break-words ${access.ready ? "text-emerald-300" : "text-amber-300"}`}
    >
      {access.ready ? "taOS can run agents here" : `taOS cannot run agents here: ${access.reason}`}
    </p>
  );
}
