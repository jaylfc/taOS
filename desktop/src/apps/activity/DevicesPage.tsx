import { ExternalLink, RefreshCw, Server } from "lucide-react";
import { Avatar, PillButton, RoundButton } from "@/components/look";
import { MachineLabel } from "@/components/MachineLabel";
import type { MachineRow } from "@/lib/machines";
import { feedWorker } from "./loaded-models";
import {
  normalizeBackendName, STATUS_LABEL, workerHardwareSummary, workerShortIp, workerStatus,
  type ClusterWorker, type WorkerStatus,
} from "@/lib/cluster";
import { Chip, MUTED, PageHeader, type ChipTone } from "./parts";
import { copyItem, type Menu } from "./use-menu";

const DOCS = "https://github.com/jaylfc/taOS#distributed-compute-cluster";
const TONE: Record<WorkerStatus, ChipTone> = { online: "good", stale: "warn", offline: "bad", unknown: "plain" };

function Device({ w, menu, onActivity }: { w: ClusterWorker; menu: Menu; onActivity: (name: string) => void }) {
  const status = workerStatus(w);
  const backends = w.backends ?? [];
  const capabilities = w.capabilities ?? [];
  const latent = w.tier_id ? (w.potential_capabilities ?? []).filter((c) => !capabilities.includes(c)) : [];
  const address = workerShortIp(w);
  return (
    <li
      aria-label={w.name}
      tabIndex={0}
      {...menu.bind(() => [
        { label: "Show its model activity", action: () => onActivity(feedWorker(w)) },
        ...copyItem("Copy name", w.name),
        ...copyItem("Copy address", address),
      ])}
      className="min-w-0 rounded-[20px] bg-shell-surface px-4 py-3 outline-none focus-visible:ring-2 focus-visible:ring-inset focus-visible:ring-accent"
    >
      <div className="flex min-w-0 flex-wrap items-center gap-3">
        <Avatar id={w.name} size={38} icon={Server} color="teal" offline={status !== "online"} />
        <div className="min-w-32 flex-1">
          <div className="text-sm font-semibold [overflow-wrap:anywhere]">
            <MachineLabel row={w as MachineRow} fallback={w.name} />
          </div>
          <div className={`truncate text-[13px] ${MUTED}`}>{address}</div>
        </div>
        {w.tier_id && <Chip label={`Hardware tier: ${w.tier_id}`}>{w.tier_id}</Chip>}
        <Chip tone={TONE[status]} label={`Status: ${STATUS_LABEL[status]}`}>{STATUS_LABEL[status]}</Chip>
      </div>
      <div className={`mt-2 text-[13px] [overflow-wrap:anywhere] ${MUTED}`}>{workerHardwareSummary(w)}</div>
      <div className="mt-2 flex flex-wrap items-center gap-1.5">
        {backends.length === 0 && <span className={`text-xs ${MUTED}`}>No backends loaded</span>}
        {backends.map((b, i) => <Chip key={i} title={b.type ?? b.name}>{normalizeBackendName(b.name ?? b.type ?? "backend")}</Chip>)}
      </div>
      <div className="mt-1.5 flex flex-wrap items-center gap-1.5">
        {capabilities.length === 0 && latent.length === 0 && <span className={`text-xs ${MUTED}`}>No capabilities yet</span>}
        {capabilities.map((c) => <Chip key={c} tone="good" label={`Current capability: ${c}`}>{c}</Chip>)}
        {latent.length > 0 && <span className={`text-xs ${MUTED}`}>Could also run:</span>}
        {latent.map((c) => <Chip key={c} label={`Potential capability: ${c}`}>{c}</Chip>)}
      </div>
    </li>
  );
}

export function DevicesPage({ workers, failed, menu, onRefresh, onActivity, onBack }: {
  workers: ClusterWorker[] | null; failed: boolean; menu: Menu;
  onRefresh: () => void; onActivity: (name: string) => void; onBack?: () => void;
}) {
  return (
    <>
      <PageHeader title="Devices" onBack={onBack}>
        <RoundButton icon={RefreshCw} label="Refresh devices" onClick={onRefresh} />
      </PageHeader>
      {failed && (
        <p role="alert" className="m-0 text-sm text-shell-danger">
          The device list could not be read{workers ? ". Showing the last one." : "."} Use Refresh to try again.
        </p>
      )}
      {!workers ? (
        !failed && <p role="status" className={`m-0 text-sm ${MUTED}`}>Reading the device list…</p>
      ) : workers.length === 0 ? (
        <div className="flex flex-col items-center gap-3 rounded-[20px] bg-shell-surface px-4 py-8 text-center">
          <p className="m-0 text-sm">No workers registered yet</p>
          <PillButton
            icon={ExternalLink}
            accessibleName="How to add a worker (opens docs in new tab)"
            onClick={() => window.open(DOCS, "_blank", "noopener,noreferrer")}
          >
            How to add a worker
          </PillButton>
        </div>
      ) : (
        <>
          <p className={`m-0 text-[13px] ${MUTED}`}>{workers.length === 1 ? "1 worker" : `${workers.length} workers`}</p>
          <ul aria-label="Cluster workers" className="m-0 grid list-none grid-cols-[repeat(auto-fill,minmax(min(22rem,100%),1fr))] gap-3 p-0">
            {workers.map((w) => <Device key={w.name} w={w} menu={menu} onActivity={onActivity} />)}
          </ul>
        </>
      )}
    </>
  );
}
