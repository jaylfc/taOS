import type { ClusterWorker } from "@/lib/cluster";
import { MachineLabel } from "@/components/MachineLabel";
import { isControllerRow, type MachineRow } from "@/lib/machines";
import { hardwareLabel, join, type HwShape } from "./format";
import { Chip, Heading, MUTED, PageHeader, type ChipTone } from "./parts";
import { copyItem, type Menu } from "./use-menu";
import type { ActivityData, SchedulerStats, SchedulerTask } from "./types";

const TIERS = ["GPU", "NPU", "CPU", "CLUSTER"];
const KINDS = ["gpu", "npu", "cpu"] as const;

const TASK_TONE: Record<string, ChipTone> = { complete: "good", running: "info", error: "bad", rejected: "warn" };

function Card({ tier, name, side, where, ready, latent, dim }: {
  tier: string; name: string; side: string; where: React.ReactNode; ready: string[]; latent: string[]; dim?: boolean;
}) {
  return (
    <li className="min-w-0 rounded-[20px] bg-shell-surface px-4 py-3">
      <div className="flex min-w-0 items-center gap-2">
        <Chip>{tier}</Chip>
        <span className="min-w-0 flex-1 truncate text-sm font-semibold" title={name}>{name}</span>
        <span className={`shrink-0 text-xs tabular-nums ${MUTED}`}>{side}</span>
      </div>
      <div className={`mt-1 text-[13px] [overflow-wrap:anywhere] ${MUTED}`}>{where}</div>
      {(ready.length > 0 || latent.length > 0) && (
        <div className="mt-2 flex flex-wrap items-center gap-1.5">
          {ready.map((c) => <Chip key={c} tone={dim ? "plain" : "good"} title="Ready now: a backend is loaded">{c}</Chip>)}
          {latent.length > 0 && <span className={`text-xs ${MUTED}`}>Could also run:</span>}
          {latent.map((c) => <Chip key={c} title="Supported by this hardware, no backend loaded">{c}</Chip>)}
        </div>
      )}
    </li>
  );
}

/** One card for each processor a worker has. The controller registers itself as
 *  a worker too: only hardware its own scheduler does not list is added. */
function workerCards(w: ClusterWorker, controllerTiers: Set<number>) {
  const hw = w.hardware as HwShape | undefined;
  const self =
    ((w as MachineRow).is_controller ?? w.name === "local") ||
    /\/\/(127\.0\.0\.1|localhost|\[::1\])(:|\/|$)/.test(w.url || "");
  const ready = w.capabilities ?? [];
  const latent = ((w.potential_capabilities ?? []) as string[]).filter((c) => !ready.includes(c));
  return KINDS.map((kind, tier) => ({ kind, tier, label: hardwareLabel(kind, hw) }))
    .filter((c) => c.label && !(self && controllerTiers.has(c.tier)))
    .map((c) => {
      const cores = c.kind === "cpu" ? hw?.cpu?.cores : c.kind === "npu" ? hw?.npu?.cores : 0;
      return (
        <Card
          key={`${w.name}-${c.kind}`}
          tier={TIERS[c.tier]!}
          name={c.label}
          side={w.status === "online" ? "online" : w.status || "unknown"}
          dim={w.status !== "online"}
          where={<>
            {isControllerRow(w as MachineRow) ? "host" : "worker"}, <MachineLabel row={w as MachineRow} fallback={w.name} />
            {cores ? `, ${cores} cores` : ""}
          </>}
          ready={ready}
          latent={latent}
        />
      );
    });
}

export function JobsPage({ data, scheduler, noScheduler, tasks, outOfDate, workers, menu, onBack }: {
  data: ActivityData; scheduler: SchedulerStats | null; noScheduler: boolean; tasks: SchedulerTask[];
  outOfDate: boolean; workers: ClusterWorker[]; menu: Menu; onBack?: () => void;
}) {
  if (!scheduler) {
    return (
      <>
        <PageHeader title="Jobs" onBack={onBack} />
        <p className={`m-0 text-sm ${MUTED}`}>
          {noScheduler ? "The controller has no job scheduler." : "The jobs could not be read yet. Trying again."}
        </p>
      </>
    );
  }
  const counts = [
    ["submitted", scheduler.submitted, ""], ["completed", scheduler.completed, ""], ["active", scheduler.active, ""],
    ["rejected", scheduler.rejected, "text-(--color-shell-hue-yellow)"], ["errors", scheduler.errors, "text-shell-danger"],
  ] as const;
  const tiers = new Set(scheduler.resources.map((r) => r.tier));
  return (
    <>
      <PageHeader title="Jobs" onBack={onBack} />
      {outOfDate && (
        <p role="status" className={`m-0 text-sm ${MUTED}`}>The jobs could not be read again. What is here may be out of date.</p>
      )}
      <ul aria-label="Job counts" className="m-0 flex list-none flex-wrap gap-x-8 gap-y-2 p-0">
        {counts.map(([word, n, tone]) => (
          <li key={word} aria-label={`${n} ${word}`}>
            <div className={`text-xl font-semibold tabular-nums ${n > 0 ? tone : ""}`}>{n}</div>
            <div className={`text-[13px] ${MUTED}`}>{word}</div>
          </li>
        ))}
      </ul>
      <ul aria-label="What jobs can run on" className="m-0 grid list-none grid-cols-[repeat(auto-fill,minmax(min(20rem,100%),1fr))] gap-3 p-0">
        {scheduler.resources.map((r) => {
          const kind = KINDS[r.tier];
          const name = (kind && hardwareLabel(kind, data.hardware as HwShape)) || r.name;
          return (
            <Card
              key={r.name}
              tier={TIERS[r.tier] ?? "?"}
              name={name}
              side={`${r.in_flight} active, ${r.concurrency} slots`}
              where={<>
                <MachineLabel row={r as MachineRow} fallback="Controller" />
                {", "}{join([r.platform, join([r.runtime]) && `${r.runtime} ${r.runtime_version ?? ""}`.trim()])}
              </>}
              ready={r.capabilities}
              latent={r.potential_capabilities.filter((c) => !r.capabilities.includes(c))}
            />
          );
        })}
        {workers.flatMap((w) => workerCards(w, tiers))}
      </ul>
      {tasks.length > 0 && (
        <section aria-label="Recent jobs">
          <Heading className="mb-2">Recent jobs</Heading>
          <ul className="m-0 list-none divide-y divide-shell-border rounded-[20px] bg-shell-surface px-4 py-0.5">
            {tasks.slice(0, 8).map((t) => (
              <li
                key={t.task_id}
                tabIndex={0}
                {...menu.bind(() => copyItem("Copy job id", t.task_id))}
                className="flex flex-wrap items-center gap-x-3 gap-y-0.5 py-2 text-[13px] outline-none max-md:min-h-11 focus-visible:ring-2 focus-visible:ring-inset focus-visible:ring-accent"
              >
                <span className="w-20 shrink-0"><Chip tone={TASK_TONE[t.status]}>{t.status}</Chip></span>
                <span className="min-w-24 flex-1 truncate font-medium">{t.capability}</span>
                <span className={`truncate ${MUTED}`}>{join([t.resource, t.submitter])}</span>
                <span className={`w-14 shrink-0 text-right tabular-nums ${MUTED}`}>
                  {t.elapsed_seconds === null ? "" : `${t.elapsed_seconds.toFixed(1)} s`}
                </span>
              </li>
            ))}
          </ul>
        </section>
      )}
    </>
  );
}
