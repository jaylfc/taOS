import { useCallback, useState } from "react";
import { machineName, machineLabel, useComputers, type MachineRow } from "@/lib/machines";
import { RefreshCw, ExternalLink, Copy, Check, Trash2, Wand2, X, Shield, ShieldOff, LogOut } from "lucide-react";
import { Button } from "@/components/ui";
import { copyText } from "@/lib/clipboard";
import { WorkerBenchmarksSection } from "../ClusterApp.benchmarks";
import type { ClusterWorker } from "@/lib/cluster";
import { workerStatus, formatRelativeSeconds } from "@/lib/cluster";
import { StatusPill, DeviceBadge, Section } from "./parts";
import { HardwareSection } from "./HardwareSection";
import { GpuSection } from "./GpuSection";
import { NpuSection } from "./NpuSection";
import { DiskSection } from "./DiskSection";
import { OsSection } from "./OsSection";
import { BackendsSection } from "./BackendsSection";
import { ModelsSection } from "./ModelsSection";
import { CapabilitiesSection } from "./CapabilitiesSection";

export function WorkerDetail({
  worker,
  onRefresh,
  onDeregister,
  onOptimise,
  onNodeRevoke,
  onNodeBlock,
  onNodeUnblock,
  onDrain,
  busy,
}: {
  worker: ClusterWorker;
  onRefresh: () => void;
  onDeregister: (name: string) => Promise<void>;
  onOptimise: () => Promise<void>;
  onNodeRevoke: (name: string) => Promise<void>;
  onNodeBlock: (name: string) => Promise<void>;
  onNodeUnblock: (name: string) => Promise<void>;
  onDrain: (name: string, draining: boolean) => void;
  busy: boolean;
}) {
  const [copied, setCopied] = useState<"name" | "url" | null>(null);
  const status = workerStatus(worker);
  const isDevice = worker.kind === "device";
  const computers = useComputers();
  const shown = machineName(worker as MachineRow, computers, worker.name);

  const copy = useCallback(async (kind: "name" | "url", value: string) => {
    const ok = await copyText(value);
    if (ok) {
      setCopied(kind);
      window.setTimeout(() => setCopied(null), 1200);
    }
  }, []);

  return (
    <div className="flex flex-col h-full min-h-0 overflow-hidden">
      {/* Header */}
      <div className="flex flex-wrap items-start justify-between gap-2 px-4 py-3 border-b border-white/5 shrink-0">
        <div className="min-w-0 flex-1">
          <div className="flex items-center gap-2 flex-wrap">
            <h2 className="text-sm font-semibold text-shell-text">{machineLabel(worker as MachineRow, computers, worker.name)}</h2>
            <StatusPill status={status} />
            {isDevice && <DeviceBadge />}
            {worker.tier_id && (
              <span
                className="text-[9px] px-1.5 py-0.5 rounded-full bg-white/[0.05] border border-white/10 text-shell-text-tertiary font-mono"
                aria-label={`Hardware tier: ${worker.tier_id}`}
              >
                {worker.tier_id}
              </span>
            )}
          </div>
          <p className="text-[11px] text-shell-text-tertiary mt-0.5 break-all">
            {worker.url}
            {worker.last_heartbeat
              ? `  \u00b7  last seen ${formatRelativeSeconds(worker.last_heartbeat)}`
              : ""}
            {worker.platform && worker.platform !== "local" ? `  \u00b7  ${worker.platform}` : ""}
          </p>
        </div>
        <a
          href={worker.url}
          target="_blank"
          rel="noopener noreferrer"
          className="shrink-0 inline-flex items-center gap-1.5 text-[11px] px-2.5 py-1.5 rounded-md bg-white/5 border border-white/10 text-shell-text-secondary hover:bg-white/10 transition-colors min-h-[44px]"
          aria-label={`Open worker ${shown} UI in a new tab`}
        >
          <ExternalLink size={12} />
          Open worker UI
        </a>
      </div>

      {/* Body */}
      <div className="flex-1 overflow-y-auto p-4 space-y-3">
        <HardwareSection worker={worker} />
        {!isDevice && (
        <>
        <GpuSection worker={worker} />
        <NpuSection worker={worker} />
        <DiskSection worker={worker} />
        <OsSection worker={worker} />
        <BackendsSection worker={worker} />
        <ModelsSection worker={worker} />
        <CapabilitiesSection worker={worker} />
        </>
        )}
        {!isDevice && <WorkerBenchmarksSection workerName={worker.name} />}

        {/* Actions */}
        <Section title="Actions" icon={<Wand2 size={14} className="text-white/70" />}>
          <div className="flex flex-wrap gap-2">
            <Button size="sm" variant="outline" onClick={onRefresh} aria-label="Refresh cluster workers">
              <RefreshCw size={13} />
              Refresh
            </Button>
            <a
              href={worker.url}
              target="_blank"
              rel="noopener noreferrer"
              className="inline-flex items-center gap-1.5 text-xs px-3 h-8 rounded-lg border border-white/10 bg-white/5 text-shell-text-secondary hover:bg-white/10 transition-colors"
              aria-label={`Open worker ${shown} URL`}
            >
              <ExternalLink size={13} />
              Open worker URL
            </a>
            <Button
              size="sm"
              variant="outline"
              onClick={() => copy("name", worker.name)}
              aria-label="Copy worker name"
            >
              {copied === "name" ? <Check size={13} /> : <Copy size={13} />}
              {copied === "name" ? "Copied" : "Copy name"}
            </Button>
            <Button
              size="sm"
              variant="outline"
              onClick={() => copy("url", worker.url)}
              aria-label="Copy worker URL"
            >
              {copied === "url" ? <Check size={13} /> : <Copy size={13} />}
              {copied === "url" ? "Copied" : "Copy URL"}
            </Button>
            {!isDevice && (
            <>
            <Button
              size="sm"
              variant="outline"
              onClick={onOptimise}
              disabled={busy}
              aria-label="Run cluster optimiser"
              title="Ask the controller to analyse the mesh and suggest rebalancing"
            >
              <Wand2 size={13} />
              Optimise cluster
            </Button>
            <Button
              size="sm"
              variant="outline"
              onClick={() => onDrain(worker.name, worker.status === "draining")}
              disabled={busy}
              aria-label={
                worker.status === "draining"
                  ? `Cancel drain ${shown}`
                  : `Drain worker ${shown}`
              }
              title={
                worker.status === "draining"
                  ? "Cancel the drain and return the worker to online status"
                  : "Drain the worker: no new tasks are routed; running tasks finish."
              }
            >
              <X size={13} />
              {worker.status === "draining" ? "Cancel drain" : "Drain"}
            </Button>
            <Button
              size="sm"
              variant="outline"
              disabled
              aria-label="Restart worker (coming soon)"
              title="Coming soon -- no backend endpoint yet"
            >
              <RefreshCw size={13} />
              Restart
            </Button>
            </>
            )}
            {worker.blocked ? (
              <Button
                size="sm"
                variant="outline"
                onClick={() => onNodeUnblock(worker.name)}
                disabled={busy}
                aria-label={`Unblock node ${shown}`}
                title="Clear the block. The old signing key stays dead; the node must re-pair."
              >
                <ShieldOff size={13} />
                Unblock
              </Button>
            ) : (
              <>
                {worker.live_token !== false && (
                  <Button
                    size="sm"
                    variant="outline"
                    onClick={() => onNodeRevoke(worker.name)}
                    disabled={busy}
                    className="hover:bg-red-500/15 hover:text-red-300"
                    aria-label={`Revoke node ${shown}`}
                    title="Revoke this node's signing key. The node is signed out; nothing already approved is cancelled."
                  >
                    <LogOut size={13} />
                    Revoke
                  </Button>
                )}
                <Button
                  size="sm"
                  variant="outline"
                  onClick={() => onNodeBlock(worker.name)}
                  disabled={busy}
                  aria-label={`Block node ${shown}`}
                  title="Block this node. It stays signed out and cannot re-pair until unblocked."
                >
                  <Shield size={13} />
                  Block
                </Button>
              </>
            )}
            <Button
              size="sm"
              variant="outline"
              onClick={() => onDeregister(worker.name)}
              disabled={busy}
              className="hover:bg-red-500/15 hover:text-red-300"
              aria-label={`Deregister worker ${shown}`}
              title="Remove this worker from the controller registry"
            >
              <Trash2 size={13} />
              Deregister
            </Button>
          </div>
          <p className="text-[10px] text-shell-text-tertiary mt-2">
            Revoking or blocking signs the node out -- it cannot authenticate
            again. This cancels nothing already approved: in-flight tasks and
            completed work are unaffected. Unblock (not re-pair) restores
            pairing if the node was blocked.
          </p>
        </Section>
      </div>
    </div>
  );
}
