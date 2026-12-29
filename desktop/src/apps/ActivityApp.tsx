import { Activity, RefreshCw, Loader2 } from "lucide-react";
import { Button } from "@/components/ui";
import { MachineLabel } from "@/components/MachineLabel";
import type { MachineRow } from "@/lib/machines";
import { AiStackRecovery } from "./ActivityApp.aiStack";
import { ModelActivityPanel } from "./ActivityApp.modelActivity";
import { SystemHealthCard } from "./ActivityApp.systemHealth";
import { useActivityData } from "./activity/use-activity-data";
import { HardwareCards } from "./activity/HardwareCards";
import { LoadedModelsCard } from "./activity/LoadedModelsCard";
import { ClusterCard } from "./activity/ClusterCard";
import { SensorCards } from "./activity/SensorCards";
import { SchedulerCard } from "./activity/SchedulerCard";
import { ProcessesCard } from "./activity/ProcessesCard";

export function ActivityApp({ windowId: _windowId }: { windowId: string }) {
  const {
    data, loading, error, mergedLoadedModels, schedulerStats, schedulerTasks,
    clusterWorkers, fetchData, fetchCluster,
  } = useActivityData();

  if (loading && !data) {
    return (
      <div className="flex flex-col h-full bg-shell-bg-deep overflow-y-auto">
        {/* The health glance (#621) mounts in every state — it is the
            diagnostic surface for exactly the case where the activity
            telemetry below is not answering. */}
        <div className="shrink-0 p-4 pb-0">
          <SystemHealthCard />
        </div>
        <div className="flex flex-1 items-center justify-center">
          <Loader2 size={24} className="animate-spin text-shell-text-tertiary" />
        </div>
      </div>
    );
  }

  if (!data) {
    return (
      <div className="flex flex-col h-full bg-shell-bg-deep overflow-y-auto">
        <div className="shrink-0 p-4 pb-0">
          <SystemHealthCard />
        </div>
        <div className="flex flex-1 flex-col items-center justify-center gap-2 text-shell-text-tertiary">
          <Activity size={32} />
          <p className="text-sm">Activity data unavailable</p>
          {error && <p className="text-xs">{error}</p>}
        </div>
      </div>
    );
  }


  const { hardware } = data;

  return (
    <div className="flex flex-col h-full bg-shell-bg-deep overflow-hidden">
      {/* Header */}
      <div className="flex items-center justify-between px-5 py-3 border-b border-white/5">
        <div>
          <div className="flex items-center gap-2">
            <Activity size={16} className="text-accent" />
            <h1 className="text-base font-semibold text-shell-text">Activity{(data as MachineRow | null)?.device_name && <span className="ml-2 text-[11px] font-normal text-shell-text-tertiary"><MachineLabel row={data as MachineRow} /></span>}</h1>
          </div>
          <p className="text-xs text-shell-text-tertiary mt-0.5">
            {hardware.board ?? hardware.cpu?.model ?? "System"}
            {hardware.cpu?.arch && ` \u00b7 ${hardware.cpu.arch}`}
            {hardware.ram_mb && ` \u00b7 ${(hardware.ram_mb / 1024).toFixed(0)} GB RAM`}
          </p>
        </div>
        <div className="flex items-center gap-1">
          <AiStackRecovery onRecovered={fetchData} />
          <Button variant="ghost" size="icon" onClick={fetchData} aria-label="Refresh">
            <RefreshCw size={14} />
          </Button>
        </div>
      </div>

      {/* Grid */}
      <div className="flex-1 overflow-y-auto p-4 grid grid-cols-12 gap-3 auto-rows-min">
        {/* System health glance (#621) */}
        <SystemHealthCard />
        <HardwareCards data={data} />

        <LoadedModelsCard mergedLoadedModels={mergedLoadedModels} />

        <ClusterCard clusterWorkers={clusterWorkers} fetchCluster={fetchCluster} />

        <SensorCards data={data} />

        <SchedulerCard
          data={data}
          schedulerStats={schedulerStats}
          schedulerTasks={schedulerTasks}
          clusterWorkers={clusterWorkers}
        />

        {/* Model Activity feed (#208): its own surface, distinct from the
            AI-stack manager in the header (ActivityApp.aiStack.tsx). */}
        <ModelActivityPanel />

        <ProcessesCard processes={data.processes} />
      </div>
    </div>
  );
}
