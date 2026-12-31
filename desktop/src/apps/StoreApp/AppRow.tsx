import { cn } from "@/lib/utils";
import { FOCUS } from "@/components/look/styles";
import { AppIcon } from "./AppIcon";
import type { CatalogApp } from "./types";
import { GetButton } from "./GetButton";
import { InstallStatus } from "./InstallStatus";
import { AppBadges } from "./AppBadges";
import { useRowMenu } from "./row-menu";
import { useAppMenu } from "./use-app-menu";
import { useStore } from "./store-context";
import { compatVisuals } from "./compat-visuals";
import { line, sourceOf } from "./words";

/** One app in a list: icon, name, one line and its action. The words open the
 *  app's page; the button does its own thing. */
export function AppRow({ app, target, canRemove, showVersion }: {
  app: CatalogApp;
  target: string;
  canRemove?: boolean;
  showVersion?: boolean;
}) {
  const store = useStore();
  const { bind, menu } = useRowMenu(useAppMenu(app, target, store.openApp));
  const resolved = store.compatMap.get(app.id);
  const fit = compatVisuals(resolved);
  const source = sourceOf(app, store.installTargets.find((t) => t.name === target), store.runtimeHosts[app.id]);
  return (
    <div {...bind} data-testid={`store-row-${app.id}`} title={fit.tooltip || undefined} className="flex min-w-0 items-center gap-3.5 border-b border-shell-border py-[11px]">
      <button type="button" tabIndex={-1} aria-hidden="true" onClick={() => store.openApp(app, target)} className="shrink-0 rounded-[13px]">
        <AppIcon app={app} size={52} />
      </button>
      <div className="flex min-w-0 flex-1 flex-col">
        <button type="button" aria-label={app.name} aria-description={[line(app), source].filter(Boolean).join(". ")} onClick={() => store.openApp(app, target)} className={cn("flex min-w-0 flex-col rounded-lg text-left max-md:min-h-11 max-md:justify-center", FOCUS)}>
          <span className="max-w-full truncate text-[15px] font-semibold leading-5 text-shell-text">{app.name}</span>
          <span className="max-w-full truncate text-[13px] leading-[18px] text-shell-text/70">{line(app)}</span>
          {source && <span className="max-w-full truncate text-xs leading-4 text-shell-text/70">{source}</span>}
        </button>
        {showVersion && app.version && <span className="text-xs leading-4 text-shell-text/70">v{app.version}</span>}
        {resolved && resolved.compat !== "green" && <span className="truncate text-xs leading-4 text-shell-hue-orange">{fit.tooltip}</span>}
        <AppBadges
          app={app}
          installTargets={store.installTargets}
          runtimeHost={store.runtimeHosts[app.id] ?? null}
          affected={store.affected(app)}
          recommended={store.recommendedFramework === app.id}
        />
        <InstallStatus appId={app.id} />
      </div>
      <GetButton app={app} target={target} canRemove={canRemove && app.installed} />
      {menu}
    </div>
  );
}

/** Rows in as many columns as fit. */
export function RowGrid({ apps, ...row }: { apps: CatalogApp[]; target: string; canRemove?: boolean; showVersion?: boolean }) {
  return (
    <div className="grid grid-cols-[repeat(auto-fill,minmax(min(100%,300px),1fr))] gap-x-11">
      {apps.map((app) => <AppRow key={app.id} app={app} {...row} />)}
    </div>
  );
}
