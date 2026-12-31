import { Server } from "lucide-react";
import { SideItem, SideList } from "@/components/look";
import { SECTIONS, inSection, type SectionId } from "./sections";
import { useInstallEngine } from "./install-engine";
import type { CatalogApp, InstallTarget } from "./types";

export function StoreSide({ apps, current, query, onQuery, onGoto, controller, target, page, targets, offline }: {
  apps: CatalogApp[];
  current: SectionId;
  query: string;
  onQuery: (q: string) => void;
  onGoto: (s: SectionId) => void;
  controller: InstallTarget | undefined;
  /** Where Get installs on the page that is shown. */
  target: InstallTarget | undefined;
  /** The app's page that is open: the machine picked there counts. */
  page: { id: string; target: string } | null;
  targets: InstallTarget[];
  offline: boolean;
}) {
  const state = offline ? "Cannot reach the controller" : "Installs go here";
  const engine = useInstallEngine();
  const onPage = page && targets.find((t) => t.name === (engine.choice(page.id).target ?? page.target));
  const machine = offline ? controller : onPage || (target ?? controller);
  const name = machine?.friendly_name ?? machine?.label ?? "Controller";
  // With no answer the counts would be of the built-in list, not of this house.
  const count = (id: SectionId) => (offline || id === "discover" ? undefined : apps.filter((a) => inSection(a, id)).length);
  return (
    <SideList title="Store" query={query} onQueryChange={onQuery} searchLabel="Search the Store" searchPlaceholder="Search the Store" className="w-[272px] @max-3xl:w-[216px]">
      <nav aria-label="Store sections" className="flex flex-col gap-0.5">
        {SECTIONS.map((s, i) => (
          <div key={s.id} className="flex flex-col">
            {s.group && SECTIONS[i - 1]?.group !== s.group && <h3 className="m-0 px-2.5 pb-1 pt-3.5 text-[13px] font-semibold text-shell-text/70">{s.group}</h3>}
            <SideItem icon={s.icon} label={s.label} count={count(s.id)} selected={current === s.id} onClick={() => onGoto(s.id)} />
          </div>
        ))}
      </nav>
      <div role="group" aria-label={`${machine?.name === controller?.name ? "Controller" : name}, ${state}`} className="mt-auto flex shrink-0 items-center gap-3 px-2.5 pt-3">
        <Server aria-hidden size={20} strokeWidth={1.8} className="shrink-0 text-shell-text/70" />
        <span className="flex min-w-0 flex-1 flex-col">
          <span className="truncate text-[13px] font-semibold text-shell-text">{name}</span>
          <span className="truncate text-xs text-shell-text/70">{state}</span>
        </span>
        <span aria-hidden className={`size-2 shrink-0 rounded-full ${offline ? "bg-shell-hue-orange" : "bg-shell-hue-green"}`} />
      </div>
    </SideList>
  );
}
