import { Cpu } from "lucide-react";
import { GroupCard } from "@/components/look";
import type { MachineRow } from "@/lib/machines";
import { ModelActivityPanel } from "../ActivityApp.modelActivity";
import { ModelHostBadge } from "../ActivityApp.hostBadge";
import { formatMb, join } from "./format";
import { Heading, MUTED, PageHeader, WorkRow } from "./parts";
import { doing, stateOf, type ModelState, type ModelStates } from "./words";
import { copyItem, type Menu } from "./use-menu";
import type { LoadedModel } from "./types";
import type { ModelFeed } from "./use-model-activity";

function detail(m: LoadedModel, state: ModelState | undefined, now: number): string {
  const line = doing(m, state, now);
  return join([
    line,
    m.backend && !line.includes(m.backend) && m.backend,
    !!m.ram_mb && `${formatMb(m.ram_mb)} memory`,
    !!m.vram_mb && `${formatMb(m.vram_mb)} graphics memory`,
  ]);
}

export function ModelsPage({ models, failed, feed, states, now, menu, onBack }: {
  models: LoadedModel[] | null; failed: boolean; feed: ModelFeed; states: ModelStates; now: number;
  menu: Menu; onBack?: () => void;
}) {
  return (
    <>
      <PageHeader title="Models" onBack={onBack} />
      <div className="grid grid-cols-1 items-start gap-6 @[1400px]:grid-cols-2">
        <section aria-label="Loaded models" className="min-w-0">
          <Heading className="mb-2">{models ? `In memory now (${models.length})` : "In memory now"}</Heading>
          {failed && (
            <p role="alert" className="mt-0 mb-2 text-sm text-shell-danger">
              What is in memory could not be read in full.{models ? " This list may be out of date." : ""} Trying again.
            </p>
          )}
          {!models ? (
            !failed && <p className={`m-0 text-sm ${MUTED}`}>What is in memory is not known yet.</p>
          ) : models.length === 0 ? (
            <p className={`m-0 text-sm ${MUTED}`}>
              No models currently loaded. Backends report here when they hold a model in memory, on the controller or any cluster worker.
            </p>
          ) : (
            <GroupCard label="Models in memory">
              {models.map((m, i) => (
                <WorkRow
                  key={`${m.host}-${m.name}-${i}`} icon={Cpu} tone="purple" name={m.name}
                  line={detail(m, stateOf(m, states), now)} figure={m.size_mb ? formatMb(m.size_mb) : ""}
                  extra={m.host && <ModelHostBadge host={m.host} row={m as MachineRow} />}
                  tabIndex={0}
                  {...menu.bind(() => [
                    { label: "Show its activity", action: () => feed.showOnly({ model: m.name }) },
                    ...copyItem("Copy name", m.name),
                  ])}
                />
              ))}
            </GroupCard>
          )}
        </section>
        <ModelActivityPanel feed={feed} menu={menu} />
      </div>
    </>
  );
}
