import { Activity } from "lucide-react";
import { Card, CardContent } from "@/components/ui";
import { MachineLabel } from "@/components/MachineLabel";
import { isControllerRow, type MachineRow } from "@/lib/machines";
import type { ClusterWorker } from "@/lib/cluster";
import { hardwareLabel, type HwShape } from "./format";
import type { ActivityData, SchedulerStats, SchedulerTask } from "./types";

export function SchedulerCard({ data, schedulerStats, schedulerTasks, clusterWorkers }: {
  data: ActivityData;
  schedulerStats: SchedulerStats | null;
  schedulerTasks: SchedulerTask[];
  clusterWorkers: ClusterWorker[];
}) {
  return (
    <>
        {/* Resource scheduler */}
        {schedulerStats && (
          <Card className="col-span-12 p-4">
            <CardContent className="p-0">
              <div className="flex items-center justify-between mb-3">
                <div className="flex items-center gap-2">
                  <Activity size={14} className="text-cyan-400" />
                  <h3 className="text-xs font-semibold text-shell-text">Scheduler</h3>
                </div>
                <div className="flex items-center gap-3 text-[10px] text-shell-text-tertiary tabular-nums">
                  <span>submitted {schedulerStats.submitted}</span>
                  <span>done {schedulerStats.completed}</span>
                  {schedulerStats.errors > 0 && (
                    <span className="text-red-400">err {schedulerStats.errors}</span>
                  )}
                  {schedulerStats.rejected > 0 && (
                    <span className="text-amber-400">rejected {schedulerStats.rejected}</span>
                  )}
                  <span className="text-emerald-400">active {schedulerStats.active}</span>
                </div>
              </div>
              <div className="grid grid-cols-1 md:grid-cols-2 gap-2 mb-3">
                {/* Controller's local scheduler resources */}
                {schedulerStats.resources.map((r) => {
                  const tierLabel = ["GPU", "NPU", "CPU", "CLUSTER"][r.tier] ?? "?";
                  const tierColor = [
                    "text-emerald-400 bg-emerald-500/10",
                    "text-cyan-400 bg-cyan-500/10",
                    "text-sky-400 bg-sky-500/10",
                    "text-amber-400 bg-amber-500/10",
                  ][r.tier] ?? "text-shell-text-tertiary bg-white/5";
                  const ready = new Set(r.capabilities);
                  const latent = r.potential_capabilities.filter((c) => !ready.has(c));
                  // Prefer hardware model name over generic resource name
                  const controllerHw = data?.hardware as HwShape | undefined;
                  let hwLabel = "";
                  if (r.tier === 0) hwLabel = hardwareLabel("gpu", controllerHw);
                  else if (r.tier === 1) hwLabel = hardwareLabel("npu", controllerHw);
                  else if (r.tier === 2) hwLabel = hardwareLabel("cpu", controllerHw);
                  const primaryLabel = hwLabel || r.name;
                  return (
                    <div
                      key={r.name}
                      className="p-2 rounded-lg bg-white/[0.02] border border-white/5"
                    >
                      <div className="flex items-center justify-between mb-1 gap-2">
                        <div className="flex items-center gap-1.5 min-w-0">
                          <span
                            className={`text-[9px] px-1.5 py-0.5 rounded-full font-semibold ${tierColor}`}
                          >
                            {tierLabel}
                          </span>
                          <span className="text-[11px] font-medium text-shell-text truncate">
                            {primaryLabel}
                          </span>
                        </div>
                        <span
                          className="text-[10px] text-shell-text-tertiary tabular-nums shrink-0"
                          title={`${r.in_flight} tasks running, ${r.concurrency - r.in_flight} slots free`}
                        >
                          {r.in_flight} active · {r.concurrency} slots
                        </span>
                      </div>
                      <div className="text-[10px] text-shell-text-tertiary truncate">
                        <span className="text-shell-text/60"><MachineLabel row={r as MachineRow} fallback="controller" /></span> · {r.platform} · {r.runtime}
                        {r.runtime_version && ` ${r.runtime_version}`}
                      </div>
                      <div className="mt-1 flex flex-wrap gap-1">
                        {r.capabilities.map((c) => (
                          <span
                            key={`ready-${c}`}
                            className="text-[9px] px-1.5 py-0.5 rounded-full bg-cyan-500/20 text-cyan-200 font-medium"
                            title="Ready now — backend is loaded"
                          >
                            {c}
                          </span>
                        ))}
                        {latent.map((c) => (
                          <span
                            key={`latent-${c}`}
                            className="text-[9px] px-1.5 py-0.5 rounded-full bg-white/[0.03] text-shell-text-tertiary border border-white/5"
                            title="Latent — supported by this hardware class but no backend loaded"
                          >
                            {c}
                          </span>
                        ))}
                      </div>
                    </div>
                  );
                })}

                {/* Cluster workers — each hardware unit gets its own card */}
                {clusterWorkers.flatMap((w) => {
                  const hw = w.hardware as HwShape | undefined;
                  const online = w.status === "online";
                  type WorkerCard = { kind: "cpu" | "gpu" | "npu"; label: string; tierIdx: number };
                  const cards: WorkerCard[] = [];
                  const gpuLabel = hardwareLabel("gpu", hw);
                  if (gpuLabel) cards.push({ kind: "gpu", label: gpuLabel, tierIdx: 0 });
                  const npuLabel = hardwareLabel("npu", hw);
                  if (npuLabel) cards.push({ kind: "npu", label: npuLabel, tierIdx: 1 });
                  const cpuLabel = hardwareLabel("cpu", hw);
                  if (cpuLabel) cards.push({ kind: "cpu", label: cpuLabel, tierIdx: 2 });

                  // The controller self-registers as a worker named "local"
                  // (loopback url). Its NPU/CPU are already shown above as the
                  // controller's own scheduler resources, so for the local node
                  // only surface devices the controller does not already list
                  // (e.g. an integrated GPU it does not schedule on). This
                  // avoids the same physical hardware appearing twice.
                  const isSelf =
                    ((w as MachineRow).is_controller ?? w.name === "local") ||
                    /\/\/(127\.0\.0\.1|localhost|\[::1\])(:|\/|$)/.test(w.url || "");
                  const controllerTiers = new Set(schedulerStats.resources.map((res) => res.tier));
                  const visibleCards = isSelf
                    ? cards.filter((c) => !controllerTiers.has(c.tierIdx))
                    : cards;

                  const tierLabels = ["GPU", "NPU", "CPU"];
                  const tierColors = [
                    "text-emerald-400 bg-emerald-500/10",
                    "text-cyan-400 bg-cyan-500/10",
                    "text-sky-400 bg-sky-500/10",
                  ];

                  return visibleCards.map((card) => (
                    <div
                      key={`${w.name}-${card.kind}`}
                      className={`p-2 rounded-lg border ${online ? "bg-white/[0.02] border-white/5" : "bg-white/[0.01] border-white/5 opacity-60"}`}
                    >
                      <div className="flex items-center justify-between mb-1 gap-2">
                        <div className="flex items-center gap-1.5 min-w-0">
                          <span className={`text-[9px] px-1.5 py-0.5 rounded-full font-semibold ${tierColors[card.tierIdx]}`}>
                            {tierLabels[card.tierIdx]}
                          </span>
                          <span className="text-[11px] font-medium text-shell-text truncate">
                            {card.label}
                          </span>
                        </div>
                        <span className="text-[10px] text-shell-text-tertiary shrink-0">
                          {online ? "online" : w.status}
                        </span>
                      </div>
                      <div className="text-[10px] text-shell-text-tertiary truncate">
                        <span className="text-blue-400/80">{isControllerRow(w as MachineRow) ? "host" : "worker"}</span> · <MachineLabel row={w as MachineRow} fallback={w.name} />
                        {hw?.cpu?.cores && card.kind === "cpu" && ` · ${hw.cpu.cores} cores`}
                        {hw?.npu?.cores && card.kind === "npu" && ` · ${hw.npu.cores} cores`}
                      </div>
                      <div className="mt-1 flex flex-wrap gap-1">
                        {(() => {
                          const ready = new Set(w.capabilities || []);
                          const potential = (w.potential_capabilities || []) as string[];
                          const latent = potential.filter((c) => !ready.has(c));
                          return [
                            ...(w.capabilities || []).map((c) => (
                              <span
                                key={`worker-ready-${c}`}
                                className="text-[9px] px-1.5 py-0.5 rounded-full bg-cyan-500/20 text-cyan-200 font-medium"
                                title="Ready now — backend is loaded"
                              >
                                {c}
                              </span>
                            )),
                            ...latent.map((c) => (
                              <span
                                key={`worker-latent-${c}`}
                                className="text-[9px] px-1.5 py-0.5 rounded-full bg-white/[0.03] text-shell-text-tertiary border border-white/5"
                                title="Latent — supported by this hardware but no backend loaded yet"
                              >
                                {c}
                              </span>
                            )),
                          ];
                        })()}
                      </div>
                    </div>
                  ));
                })}
              </div>
              {schedulerTasks.length > 0 && (
                <div className="mt-2 space-y-0.5">
                  <div className="text-[10px] text-shell-text-tertiary mb-1">Recent tasks</div>
                  {schedulerTasks.slice(0, 8).map((t) => {
                    const statusColor =
                      t.status === "complete"
                        ? "text-emerald-400"
                        : t.status === "running"
                        ? "text-cyan-400"
                        : t.status === "error"
                        ? "text-red-400"
                        : t.status === "rejected"
                        ? "text-amber-400"
                        : "text-shell-text-tertiary";
                    return (
                      <div
                        key={t.task_id}
                        className="flex items-center gap-2 text-[10px] py-0.5 tabular-nums"
                      >
                        <span className={`${statusColor} w-16`}>{t.status}</span>
                        <span className="text-shell-text-secondary w-28 truncate">{t.capability}</span>
                        <span className="text-shell-text w-28 truncate">{t.resource ?? "-"}</span>
                        <span className="text-shell-text-tertiary flex-1 truncate">{t.submitter}</span>
                        <span className="text-shell-text-tertiary w-14 text-right">
                          {t.elapsed_seconds != null ? `${t.elapsed_seconds.toFixed(1)}s` : ""}
                        </span>
                      </div>
                    );
                  })}
                </div>
              )}
            </CardContent>
          </Card>
        )}
    </>
  );
}
