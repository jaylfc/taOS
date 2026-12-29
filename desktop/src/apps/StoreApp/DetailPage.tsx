import { useEffect, useRef, type ReactNode } from "react";
import { ArrowLeft, ExternalLink } from "lucide-react";
import { RoundButton } from "@/components/look";
import { HostBadge } from "@/components/HostBadge";
import { TargetOptions } from "./DevicePillBar";
import { AppIcon, StoreCover } from "./AppIcon";
import { GetButton } from "./GetButton";
import { InstallStatus } from "./InstallStatus";
import { AppBadges } from "./AppBadges";
import { useInstallEngine } from "./install-engine";
import { useStore } from "./store-context";
import { resolveRuntimeHostName } from "./runtime-host";
import { openSite, projectSite } from "./use-app-menu";
import { fitOf, line } from "./words";
import type { CatalogApp } from "./types";

const FIT_TONE = { good: "text-shell-hue-green", slow: "text-shell-hue-orange", no: "text-shell-danger" };
const SELECT = "h-9 min-w-0 max-w-full rounded-full border-0 bg-shell-surface-active px-3 text-[13px] text-shell-text outline-none focus-visible:ring-2 focus-visible:ring-accent max-md:h-11";

function Choice({ label, value, onChange, children }: { label: string; value: string; onChange: (v: string) => void; children: ReactNode }) {
  return (
    <label className="flex min-w-0 flex-col gap-1.5 text-[15px] font-semibold text-shell-text">
      {label}
      <select aria-label={label} value={value} onChange={(e) => onChange(e.target.value)} className={SELECT}>{children}</select>
    </label>
  );
}

/** One app: what it is, what it needs and its one action. */
export function DetailPage({ app, target, onBack }: { app: CatalogApp; target: string; onBack: () => void }) {
  const store = useStore();
  const engine = useInstallEngine();
  const back = useRef<HTMLButtonElement>(null);
  useEffect(() => { back.current?.focus(); }, [app.id]);

  const chosen = engine.choice(app.id);
  const host = store.runtimeHosts[app.id] ?? null;
  const hostName = app.installed ? resolveRuntimeHostName(host, store.installTargets) : null;
  const picked = store.installTargets.find((t) => t.name === (chosen.target ?? target));
  const fit = fitOf(app, picked?.tier_id, !picked || picked.name === "local" ? undefined : picked.friendly_name ?? picked.label);
  const site = projectSite(app);
  const variants = app.variants ?? [];
  const licence = app.weights_license || app.license;
  const facts: Array<[string, ReactNode]> = [
    ["Runs on", hostName ? <HostBadge host={hostName} /> : app.installed ? "" : picked?.friendly_name ?? picked?.label ?? ""],
    ["Version", app.version],
    ["Licence", licence],
    ["Stars", app.stars ? app.stars.toLocaleString("en-GB") : ""],
  ];

  return (
    <article aria-label={app.name} className="flex flex-col gap-6">
      <RoundButton ref={back} icon={ArrowLeft} label="Back to the list" onClick={onBack} className="-ml-2" />
      <div className="flex flex-wrap items-center gap-x-5 gap-y-4">
        <AppIcon app={app} size={96} />
        <div className="flex min-w-[200px] flex-1 flex-col gap-1">
          <h2 className="m-0 text-[28px] font-bold leading-[34px] tracking-tight text-shell-text [overflow-wrap:anywhere]">{app.name}</h2>
          <p className="m-0 line-clamp-2 text-[15px] text-shell-text/70">{line(app)}</p>
          {fit && <p className={`m-0 text-[13px] font-semibold ${FIT_TONE[fit.tone]}`}>{fit.text}</p>}
          <AppBadges app={app} installTargets={store.installTargets} runtimeHost={null} affected={store.affected(app)} recommended={store.recommendedFramework === app.id} />
        </div>
        <div className="flex items-center gap-3">
          <GetButton app={app} target={target} canRemove={app.installed} large />
          {site && <RoundButton icon={ExternalLink} label={`Project website of ${app.name}`} onClick={() => openSite(site)} className="size-11" />}
        </div>
      </div>
      <InstallStatus appId={app.id} />
      {app.coverImage && (
        <div className="relative h-[330px] max-h-[56vw] shrink-0 overflow-hidden rounded-[20px]">
          <StoreCover app={app} />
        </div>
      )}
      <dl className="m-0 grid grid-cols-[repeat(auto-fit,minmax(140px,1fr))] gap-4">
        {facts.filter(([, v]) => v).map(([k, v]) => (
          <div key={k} className="flex min-w-0 flex-col gap-0.5">
            <dt className="text-xs text-shell-text/70">{k}</dt>
            <dd className="m-0 text-sm font-semibold text-shell-text [overflow-wrap:anywhere]">{v}</dd>
          </div>
        ))}
      </dl>
      {app.description && (
        <section className="flex flex-col gap-1.5">
          <h3 className="m-0 text-[15px] font-semibold text-shell-text">About</h3>
          <p className="m-0 max-w-[72ch] text-[15px] leading-[23px] text-shell-text/70 [overflow-wrap:anywhere]">{app.description}</p>
        </section>
      )}
      {!app.installed && (store.installTargets.length > 1 || variants.length > 1) && (
        <div className="flex flex-wrap gap-4">
          {store.installTargets.length > 1 && (
            <Choice label="Install on" value={chosen.target ?? target} onChange={(v) => engine.choose(app.id, { target: v })}>
              <TargetOptions targets={store.installTargets} />
            </Choice>
          )}
          {variants.length > 1 && (
            <Choice label="Version to download" value={chosen.variant ?? "auto"} onChange={(v) => engine.choose(app.id, { variant: v })}>
              <option value="auto">Auto (recommended)</option>
              {variants.map((v) => <option key={v.id} value={v.id}>{v.name ?? v.id}</option>)}
            </Choice>
          )}
        </div>
      )}
    </article>
  );
}
