import { BookOpen, Cpu, Image as ImageIcon, MessageSquare, Play } from "lucide-react";
import type { Tone } from "@/components/look";
import type { MachineRow } from "@/lib/machines";
import { ModelHostBadge } from "../ActivityApp.hostBadge";
import { formatMb } from "./format";
import { Heading, MUTED, WorkRow } from "./parts";
import { ago, doing, job, stateOf, type JobKind, type ModelStates } from "./words";
import { copyItem, type Menu } from "./use-menu";
import type { LoadedModel, SchedulerTask } from "./types";

export const JOB_LOOK: Record<JobKind, { icon: typeof Play; tone: Tone }> = {
  image: { icon: ImageIcon, tone: "orange" },
  memory: { icon: BookOpen, tone: "green" },
  chat: { icon: MessageSquare, tone: "blue" },
  other: { icon: Play, tone: "orange" },
};

export const modelSize = (m: LoadedModel) => {
  const mb = (m.ram_mb ?? 0) + (m.vram_mb ?? 0) || (m.size_mb ?? 0);
  return mb > 0 ? formatMb(mb) : "";
};

function elapsed(t: SchedulerTask, now: number): string {
  const s = t.started_at ? now - t.started_at : t.elapsed_seconds;
  if (s === null || s < 0) return "";
  return s < 60 ? `${Math.round(s)} s` : ago(s);
}

/** "In memory now" and "Working on", each gone when it has nothing to show. */
export function NowLists({ models, modelsFailed, tasks, tasksOld, states, now, menu, onModel }: {
  models: LoadedModel[]; modelsFailed: boolean; tasks: SchedulerTask[]; tasksOld: boolean; states: ModelStates; now: number;
  menu: Menu; onModel: (name: string) => void;
}) {
  const running = tasks.filter((t) => t.status === "running");
  if (!models.length && !running.length) return null;
  return (
    <div className="grid gap-x-12 gap-y-4 @2xl:grid-cols-2">
      {models.length > 0 && (
        <section aria-label="In memory now" className="min-w-0">
          <Heading>In memory now</Heading>
          {modelsFailed && (
            <p role="status" className={`m-0 text-[13px] ${MUTED}`}>Not all of it could be read. This list may be out of date.</p>
          )}
          <div className="divide-y divide-shell-border">
            {models.map((m, i) => (
              <WorkRow
                key={`${m.host}-${m.name}-${i}`} icon={Cpu} tone="purple" name={m.name}
                line={doing(m, stateOf(m, states), now)} figure={modelSize(m)}
                extra={m.host && <ModelHostBadge host={m.host} row={m as MachineRow} />}
                tabIndex={0}
                {...menu.bind(() => [
                  { label: "Show its activity", action: () => onModel(m.name) },
                  ...copyItem("Copy name", m.name),
                ])}
              />
            ))}
          </div>
        </section>
      )}
      {running.length > 0 && (
        <section aria-label="Working on" className="min-w-0">
          <Heading>Working on</Heading>
          {tasksOld && (
            <p role="status" className={`m-0 text-[13px] ${MUTED}`}>The jobs could not be read again. This list may be out of date.</p>
          )}
          <div className="divide-y divide-shell-border">
            {running.map((t) => {
              const { text, kind } = job(t.capability);
              return (
                <WorkRow
                  key={t.task_id} {...JOB_LOOK[kind]} name={text}
                  line={[t.submitter && `for ${t.submitter}`, t.resource && `on ${t.resource}`].filter(Boolean).join(" ")}
                  figure={elapsed(t, now)}
                  tabIndex={0}
                  {...menu.bind(() => copyItem("Copy job id", t.task_id))}
                />
              );
            })}
          </div>
        </section>
      )}
    </div>
  );
}
