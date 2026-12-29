import { Boxes, Brain, Code2, Eye, Image as ImageIcon, Mic, RefreshCw } from "lucide-react";
import { RoundButton } from "@/components/look";
import { MachineLabel } from "@/components/MachineLabel";
import type { MachineRow } from "@/lib/machines";
import { formatRelativeSeconds } from "@/lib/cluster";
import {
  formatDuration, formatTokens, modelEventLabel, modelIconKind, MODEL_EVENT_REQUEST_FINISH,
} from "@/lib/model-activity-api";
import { useModelActivity, type ModelFeed } from "./activity/use-model-activity";
import { Chip, Heading, MUTED, type ChipTone } from "./activity/parts";
import { copyItem, useMenu, type Menu } from "./activity/use-menu";

// #208: the Model Activity panel. A timeline of model-level events: load,
// unload, eviction, shrink, route change and inference request lifecycle.
//
// NOTE: this is NOT the AI-stack manager (ActivityApp.aiStack.tsx). That
// surface restarts services; this one is an event feed.

const ICONS = { brain: Brain, vector: Boxes, image: ImageIcon, audio: Mic, vision: Eye, code: Code2 } as const;

const TONES: Record<string, ChipTone> = {
  "model.load": "good", "request.finish": "good", "model.shrink": "warn",
  "model.evict": "bad", "model.route": "info", "request.start": "info",
};

const SELECT =
  "h-9 min-w-0 max-w-[11rem] truncate rounded-full border-0 bg-shell-surface-active px-3 text-[13px] font-semibold text-shell-text outline-none focus-visible:ring-2 focus-visible:ring-accent max-md:h-11";

export function ModelActivityPanel({ feed, menu }: { feed?: ModelFeed; menu?: Menu } = {}) {
  return feed && menu ? <Panel feed={feed} menu={menu} /> : <Alone />;
}

function Alone() {
  const feed = useModelActivity();
  const menu = useMenu();
  return (<><Panel feed={feed} menu={menu} />{menu.menu}</>);
}

function Filter({ label, all, value, options, words, onChange }: {
  label: string; all: string; value: string; options: string[];
  words?: (v: string) => React.ReactNode; onChange: (v: string) => void;
}) {
  // a chosen value stays listed even before an event carries it
  const list = value && !options.includes(value) ? [value, ...options] : options;
  return (
    <select aria-label={label} className={SELECT} value={value} onChange={(e) => onChange(e.target.value)}>
      <option value="">{all}</option>
      {list.map((o) => <option key={o} value={o}>{words ? words(o) : o}</option>)}
    </select>
  );
}

function Panel({ feed, menu }: { feed: ModelFeed; menu: Menu }) {
  const { events, loading, live, error } = feed;
  return (
    <section aria-label="Model activity" className="min-w-0">
      <div className="mb-2 flex items-center gap-2">
        <Heading className="whitespace-nowrap">Model activity</Heading>
        <span className={`flex items-center gap-1.5 text-xs ${MUTED}`}>
          <i aria-hidden="true" className={`size-2 rounded-full ${live ? "bg-(--color-shell-hue-green)" : "bg-(--color-shell-hue-grey)"}`} />
          <span data-testid="model-activity-status">{live ? "live" : "offline"}</span>
        </span>
        <span className="flex-1" />
        <RoundButton icon={RefreshCw} label="Refresh model activity" onClick={feed.reload} />
      </div>
      <div className="mb-3 flex flex-wrap gap-2">
        <Filter label="Filter by worker" all="All workers" value={feed.worker} options={feed.workers}
          words={(w) => <MachineLabel row={{ name: w }} />} onChange={feed.setWorker} />
        <Filter label="Filter by model" all="All models" value={feed.model} options={feed.models} onChange={feed.setModel} />
        <Filter label="Filter by event type" all="All events" value={feed.event} options={feed.eventTypes}
          words={modelEventLabel} onChange={feed.setEvent} />
      </div>

      {error && <p role="alert" className="mb-2 text-[13px] text-shell-danger">{error}</p>}

      <div data-testid="model-activity-list" className="rounded-[20px] bg-shell-surface px-4 py-1">
        {events.length === 0 && (
          <p className={`my-2 text-[13px] ${MUTED}`}>{loading ? "Loading\u2026" : "No model activity yet."}</p>
        )}
        <div className="max-h-[26rem] divide-y divide-shell-border overflow-y-auto">
          {events.map((ev) => {
            const Icon = ICONS[modelIconKind(ev.model)];
            const name = ev.model || "unknown";
            return (
              <div
                key={ev.seq}
                data-testid="model-activity-row"
                tabIndex={0}
                {...menu.bind(() => [
                  ...(ev.model ? [{ label: "Only this model", action: () => feed.setModel(ev.model) }] : []),
                  ...(ev.worker ? [{ label: "Only this worker", action: () => feed.setWorker(ev.worker) }] : []),
                  { label: "Only this kind of event", action: () => feed.setEvent(ev.event) },
                  ...copyItem("Copy model name", name),
                ])}
                className="flex flex-wrap items-center gap-x-3 gap-y-0.5 py-2 text-[13px] outline-none max-md:min-h-11 focus-visible:ring-2 focus-visible:ring-inset focus-visible:ring-accent"
              >
                <Icon aria-hidden="true" size={14} className={MUTED} />
                <span className="min-w-24 flex-1 truncate font-medium" title={name}>{name}</span>
                <span className={`hidden w-28 truncate @2xl:inline ${MUTED}`}>
                  <MachineLabel row={{ ...(ev as MachineRow), name: ev.worker }} fallback={ev.worker} />
                </span>
                <Chip tone={TONES[ev.event]}>{modelEventLabel(ev.event)}</Chip>
                <span className={`hidden w-14 text-right tabular-nums @2xl:inline ${MUTED}`}>
                  {ev.event === MODEL_EVENT_REQUEST_FINISH ? formatDuration(ev.duration_ms) : ""}
                </span>
                <span className={`hidden w-32 truncate text-right tabular-nums @2xl:inline ${MUTED}`}>{formatTokens(ev)}</span>
                <span className={`w-16 shrink-0 text-right text-xs tabular-nums ${MUTED}`}>{formatRelativeSeconds(ev.ts)}</span>
              </div>
            );
          })}
        </div>
      </div>
    </section>
  );
}
