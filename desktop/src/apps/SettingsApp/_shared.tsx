import { useState, useEffect } from "react";
import { RefreshCw } from "lucide-react";
import { Dialog, GroupCard, PillButton } from "@/components/look";

/** How much of a whole is used. */
export function ProgressBar({ value, max, label, valueText }: { value: number; max: number; label?: string; valueText?: string }) {
  const pct = max > 0 ? Math.min(100, (value / max) * 100) : 0;
  return (
    <div
      className="h-2 w-full overflow-hidden rounded-full bg-shell-surface-active"
      role="progressbar"
      aria-label={label}
      aria-valuetext={valueText}
      aria-valuenow={pct}
      aria-valuemin={0}
      aria-valuemax={100}
    >
      <div className="h-full rounded-full bg-accent transition-all motion-reduce:transition-none" style={{ width: `${pct}%` }} />
    </div>
  );
}

interface RestartOrchestratorStatus {
  phase: string;
  reason: string;
  started_at: number;
  agents: Record<string, { status: string; duration_s: number; note_path: string | null }>;
}

const AGENT_TONE: Record<string, string> = { ready: "text-shell-ok", timeout: "text-warning-text", error: "text-shell-danger" };

/** Follows a restart that has been started, and loads the page again once the
 *  controller is back. Hiding it stops nothing. */
export function RestartProgressModal({ onClose }: { onClose: () => void }) {
  const [orchStatus, setOrchStatus] = useState<RestartOrchestratorStatus | null>(null);
  const [serverBack, setServerBack] = useState(false);

  useEffect(() => {
    let cancelled = false;
    let pollOrch: ReturnType<typeof setInterval> | null = null;
    let pollServer: ReturnType<typeof setInterval> | null = null;
    let serverPollingStarted = false;

    const startServerPoll = () => {
      if (serverPollingStarted || cancelled) return;
      serverPollingStarted = true;
      if (pollOrch) clearInterval(pollOrch);
      pollServer = setInterval(async () => {
        if (cancelled) return;
        try {
          const r2 = await fetch("/api/settings/update-status");
          if (r2.ok) {
            setServerBack(true);
            if (pollServer) clearInterval(pollServer);
            setTimeout(() => {
              if (!cancelled) window.location.reload();
            }, 500);
          }
        } catch { /* server still restarting */ }
      }, 2000);
    };

    pollOrch = setInterval(async () => {
      if (cancelled) return;
      try {
        const r = await fetch("/api/system/restart/status");
        if (r.ok) {
          const data: RestartOrchestratorStatus = await r.json();
          setOrchStatus(data);
          // Switch to server-up polling once the restart is in flight.
          if (data.phase === "restarting") startServerPoll();
        }
      } catch {
        // Fetch failed: the server has gone down. Start polling for it to come back.
        startServerPoll();
      }
    }, 1000);

    return () => {
      cancelled = true;
      if (pollOrch) clearInterval(pollOrch);
      if (pollServer) clearInterval(pollServer);
    };
  }, []);

  const agents = orchStatus ? Object.entries(orchStatus.agents ?? {}) : [];
  const title = serverBack
    ? "Restarted, loading again..."
    : agents.length > 0 ? "Preparing agents for the restart" : "Restarting taOS...";

  return (
    <Dialog title={title} label="Restart progress" onClose={onClose} actions={<PillButton onClick={onClose}>Hide</PillButton>}>
      {agents.length > 0 && (
        <GroupCard label="Agent preparation status">
          {agents.map(([name, info]) => (
            <div key={name} className="flex min-w-0 flex-1 items-center justify-between gap-3 text-sm">
              <span className="truncate font-medium">{name}</span>
              <span className={`flex items-center gap-1.5 text-[13px] ${AGENT_TONE[info.status] ?? "text-shell-text/70"}`}>
                {!(info.status in AGENT_TONE) && <RefreshCw size={12} aria-hidden="true" className="animate-spin motion-reduce:animate-none" />}
                {info.status}
              </span>
            </div>
          ))}
        </GroupCard>
      )}
      <p role="status" className="m-0 text-[13px] text-shell-text/70">
        {serverBack ? "The controller is back."
          : !orchStatus ? "Connecting..."
          : orchStatus.phase === "restarting" ? "Waiting for the controller to come back..."
          : "The restart goes on when this is hidden."}
      </p>
    </Dialog>
  );
}
