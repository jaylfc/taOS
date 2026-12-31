import { useEffect, useRef, useState } from "react";
import { Ellipsis, RefreshCw, RotateCcw, Server } from "lucide-react";
import { Avatar, PillButton, RoundButton } from "@/components/look";
import { useProcessStore } from "@/stores/process-store";
import { useIsMobile } from "@/hooks/use-is-mobile";
import { useComputers, type MachineRow } from "@/lib/machines";
import { AiStackRecovery } from "./ActivityApp.aiStack";
import { SystemHealthCard } from "./ActivityApp.systemHealth";
import { DeviceSections } from "./activity/DeviceSections";
import { DevicesPage } from "./activity/DevicesPage";
import { gigabytes, join } from "./activity/format";
import { JobsPage } from "./activity/JobsPage";
import { Meters } from "./activity/Meters";
import { ModelsPage } from "./activity/ModelsPage";
import { NowLists } from "./activity/NowPage";
import { MUTED } from "./activity/parts";
import { ProgramsPage } from "./activity/ProgramsPage";
import { PhoneRows, SideNav } from "./activity/SideNav";
import { StateView } from "./activity/StateView";
import { useActivityData } from "./activity/use-activity-data";
import { useMenu } from "./activity/use-menu";
import { useModelActivity } from "./activity/use-model-activity";
import { controllerName, modelStates, sectionLines } from "./activity/words";
import type { ActivityData, Page } from "./activity/types";

/** A window this narrow shows a list, then a page, like a phone. */
const COMPACT = 680;

function useCompact() {
  const mobile = useIsMobile();
  const root = useRef<HTMLDivElement>(null);
  const [width, setWidth] = useState(0);
  useEffect(() => {
    const el = root.current;
    if (!el || typeof ResizeObserver === "undefined") return;
    const watch = new ResizeObserver(([entry]) => setWidth(entry!.contentRect.width));
    watch.observe(el);
    return () => watch.disconnect();
  }, []);
  return { root, compact: mobile || (width > 0 && width < COMPACT) };
}

function hardwareLine(data: ActivityData): string {
  const cores = data.cpu.cores?.length ?? 0;
  const mb = data.hardware.ram_mb || data.memory.total_mb || 0;
  return join([cores > 0 && `${cores} cores`, mb > 0 && `${gigabytes(Math.round(mb / 1024) * 1024)} GB memory`]);
}

export function ActivityApp({ windowId }: { windowId: string }) {
  const activity = useActivityData();
  const feed = useModelActivity();
  const menu = useMenu();
  const computers = useComputers();
  const { root, compact } = useCompact();
  const minimised = useProcessStore((s) => s.windows.some((w) => w.id === windowId && w.minimized));
  const [page, setPage] = useState<Page>("now");
  const cameFrom = useRef<Page | null>(null);

  const { data, failure, loading, fetchData, fetchCluster } = activity;
  const now = Date.now() / 1000;
  // a filtered list cannot say what every model is doing
  const filtered = !!(feed.worker || feed.model || feed.event);
  const states = feed.loading || feed.error || filtered ? {} : modelStates(feed.events);
  const lines = sectionLines(activity, states, now);
  const controller = controllerName(data as MachineRow | null, computers);

  const back = () => {
    cameFrom.current = page;
    setPage("now");
  };
  // going back on a phone puts the focus on the row that was left
  useEffect(() => {
    if (page !== "now" || !cameFrom.current) return;
    root.current?.querySelector<HTMLElement>(`[data-section="${cameFrom.current}"]`)?.focus();
    cameFrom.current = null;
  }, [page, root]);

  const onBack = compact ? back : undefined;
  const showModel = (name: string) => {
    feed.showOnly({ model: name });
    setPage("models");
  };

  const refresh = () => {
    void fetchData();
    void fetchCluster();
    void activity.readOthers();
  };

  // one recovery for both headers: a resize must not lose an open dialog
  const header = data && (
    <AiStackRecovery
      onRecovered={fetchData}
      hidden={minimised}
      trigger={(ask) => compact ? (
        <header>
          <div className="flex items-center gap-3">
            <h1 className="m-0 flex-1 text-[30px] font-bold leading-[38px] tracking-tight">Activity</h1>
            <RoundButton
              icon={Ellipsis} label="More" aria-haspopup="menu"
              {...menu.bind(() => [{ label: "Restart AI services", action: ask }, { label: "Refresh", action: refresh }])}
              onClick={(e) => menu.openAt(e.currentTarget, [
                { label: "Restart AI services", action: ask }, { label: "Refresh", action: refresh },
              ])}
            />
          </div>
          <p className={`m-0 text-sm [overflow-wrap:anywhere] ${MUTED}`}>{join([controller, hardwareLine(data)])}</p>
        </header>
      ) : (
        <header
          className="flex flex-wrap items-center gap-4"
          {...menu.bind(() => [{ label: "Restart AI services", action: ask }, { label: "Refresh", action: refresh }])}
        >
          <Avatar id="controller" size={64} icon={Server} color="blue" />
          <div className="min-w-40 flex-1">
            <h1 className="m-0 truncate text-2xl font-bold leading-[30px] tracking-tight" title={controller}>{controller}</h1>
            <p className={`m-0 text-sm ${MUTED}`}>{hardwareLine(data)}</p>
          </div>
          <div className="flex items-center gap-3">
            <PillButton icon={RotateCcw} onClick={ask}>Restart AI services</PillButton>
            <RoundButton icon={RefreshCw} label="Refresh" onClick={refresh} />
          </div>
        </header>
      )}
    />
  );

  const pageBody = () => {
    if (!data) return <StateView loading={loading} failure={failure} onRetry={refresh} />;
    switch (page) {
      case "models":
        return <ModelsPage models={activity.models} failed={activity.modelsFailed} feed={feed} states={states} now={now} menu={menu} onBack={onBack} />;
      case "jobs":
        return (
          <JobsPage data={data} scheduler={activity.scheduler} noScheduler={activity.noScheduler}
            tasks={activity.tasks} outOfDate={activity.jobsFailed} workers={activity.workers ?? []} menu={menu} onBack={onBack} />
        );
      case "devices":
        return (
          <DevicesPage workers={activity.workers} failed={activity.workersFailed} menu={menu} onBack={onBack}
            onRefresh={fetchCluster}
            onActivity={(name) => {
              feed.showOnly({ worker: name });
              setPage("models");
            }} />
        );
      case "programs":
        return <ProgramsPage processes={data.processes ?? []} menu={menu} onRefresh={fetchData} onBack={onBack} />;
      default:
        return (
          <>
            {header}
            <Meters data={data} history={activity.history} card={compact} menu={menu} />
            {activity.others.length > 0 && (
              <DeviceSections devices={activity.others} failed={activity.othersFailed} isAdmin={activity.isAdmin} menu={menu} />
            )}
            {compact && <PhoneRows lines={lines} onChoose={setPage} />}
            {!compact && (
              <NowLists models={activity.models ?? []} modelsFailed={activity.modelsFailed} tasks={activity.tasks} tasksOld={activity.jobsFailed}
                states={states} now={now} menu={menu} onModel={showModel} />
            )}
          </>
        );
    }
  };

  const onNow = !data || page === "now";

  return (
    <div
      ref={root}
      className="flex h-full min-h-0 bg-shell-bg text-shell-text"
      onKeyDown={(e) => {
        if (e.key === "Escape" && compact && page !== "now" && !e.defaultPrevented) back();
      }}
    >
      {!compact && <SideNav page={page} lines={lines} machines={activity.others.length ? "Every machine" : `Everything on ${controller}`} menu={menu} onChoose={setPage} />}
      <main data-focus-home tabIndex={-1} className="@container min-w-0 flex-1 overflow-y-auto outline-none">
        <div className={compact ? "flex flex-col gap-3 p-4" : "mx-auto flex max-w-[2200px] flex-col gap-5 px-6 py-6 @3xl:px-9"}>
          {data && failure && (
            <div role="alert" className="flex flex-wrap items-center gap-3 rounded-[20px] bg-shell-surface px-4 py-2.5">
              <p className="m-0 min-w-0 flex-1 text-sm">
                {failure.kind === "offline" ? "Can't reach the controller." : failure.message} Showing the last reading.
              </p>
              <PillButton onClick={refresh}>Try again</PillButton>
            </div>
          )}
          <div className={onNow ? "grid grid-cols-1 items-start gap-5 @[1600px]:grid-cols-[minmax(0,1fr)_minmax(0,28rem)] @[1600px]:gap-10" : "flex flex-col"}>
            <div className="flex min-w-0 flex-col gap-4">{pageBody()}</div>
            {/* mounted once for the life of the window: its probes are slow, and it
                is the glance that still works when the readings do not (#621) */}
            <div hidden={!onNow} className="min-w-0">
              <SystemHealthCard menu={menu} />
            </div>
          </div>
        </div>
      </main>
      {menu.menu}
    </div>
  );
}
