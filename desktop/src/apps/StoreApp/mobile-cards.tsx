import { useCallback } from "react";
import { Check, Loader2, Star } from "lucide-react";
import type { CatalogApp, InstallTarget } from "./types";
import { AppIcon, StoreCover } from "./AppIcon";
import { useGatedInstall } from "./useGatedInstall";
import { HostBadge } from "@/components/HostBadge";
import { resolveRuntimeHostName } from "./runtime-host";

function formatStars(n: number): string { return n >= 1000 ? `${(n / 1000).toFixed(1)}k` : String(n); }

/* The row subtitle: a tagline reads in its own sentence case; the bare
   category fallback (e.g. "agent-framework") gets de-slugged and capitalised. */
function subtitleFor(app: CatalogApp): string {
  if (app.tagline) return app.tagline;
  const raw = (app.category || app.type).replace(/-/g, " ");
  return raw.charAt(0).toUpperCase() + raw.slice(1);
}

/* ------------------------------------------------------------------
   GetButton - the App Store pill. "Get" / spinner / "Open"
   ------------------------------------------------------------------ */

function GetButton({
  app, onInstall, installTargets,
}: {
  app: CatalogApp;
  onInstall: (id: string) => void;
  installTargets: InstallTarget[];
}) {
  const { busy, failed, start, dialogs } = useGatedInstall({
    appId: app.id,
    appName: app.name,
    target: installTargets[0]?.name ?? "local",
    onInstalled: onInstall,
  });
  const handleGet = useCallback(() => {
    if (app.installed || busy) return;
    void start();
  }, [app.installed, busy, start]);

  if (app.installed) {
    // Installed services are managed elsewhere, not launched from the store,
    // so this is an honest status indicator rather than a fake "Open" action.
    return (
      <span
        role="status"
        aria-label={`${app.name} installed`}
        className="shrink-0 inline-flex items-center gap-1 text-[12px] font-semibold text-emerald-400 px-2"
      >
        <Check className="w-3.5 h-3.5" /> Installed
      </span>
    );
  }

  return (
    <>
    <button
      type="button"
      onClick={handleGet}
      disabled={busy}
      aria-label={failed ? `Retry installing ${app.name}` : `Get ${app.name}`}
      className={`shrink-0 min-w-[68px] h-9 inline-flex items-center justify-center rounded-full text-[13px] font-bold tracking-wide active:scale-[0.94] transition-transform ${
        failed
          ? "bg-rose-500/15 text-rose-300 ring-1 ring-rose-500/40"
          : "bg-shell-surface-active text-shell-text"
      }`}
    >
      {busy ? <Loader2 className="w-3.5 h-3.5 animate-spin" /> : failed ? "Retry" : "Get"}
    </button>
    {dialogs}
    </>
  );
}

/* ------------------------------------------------------------------
   AppRow - App Store list row: icon + title + subtitle + Get pill
   ------------------------------------------------------------------ */

function AppRow({ app, onInstall, installTargets, runtimeHost = null }: {
  app: CatalogApp; onInstall: (id: string) => void; installTargets: InstallTarget[];
  runtimeHost?: string | null;
}) {
  // #760: an installed app hosted on a cluster worker carries the shared
  // HostBadge here too; it sits in this flexible-width text column.
  const runtimeHostName = app.installed ? resolveRuntimeHostName(runtimeHost, installTargets) : null;
  return (
    <div className="flex items-center gap-3 py-2.5">
      <AppIcon app={app} size={56} />
      <div className="flex-1 min-w-0">
        <div className="text-[15px] font-semibold text-shell-text leading-tight truncate">{app.name}</div>
        <div className="text-[12.5px] text-shell-text-secondary leading-tight truncate">{subtitleFor(app)}</div>
        {runtimeHostName && <div className="mt-1"><HostBadge host={runtimeHostName} /></div>}
        {app.update_available && app.upstream_update_available && app.upstream_version && (
          <div className="mt-0.5 text-[11px] font-semibold text-amber-300/90 leading-tight truncate">
            v{app.upstream_pinned_version || app.version} → v{app.upstream_version}
          </div>
        )}
        {app.stars ? (
          <div className="mt-0.5 flex items-center gap-1 text-[11px] text-shell-text-tertiary">
            <Star className="w-3 h-3 fill-amber-400 text-amber-400" />
            {formatStars(app.stars)}
          </div>
        ) : null}
      </div>
      <GetButton app={app} onInstall={onInstall} installTargets={installTargets} />
    </div>
  );
}

/* A vertical list of AppRows with hairline dividers between them. */
export function AppRowList({ apps, onInstall, installTargets, runtimeHosts = {} }: {
  apps: CatalogApp[]; onInstall: (id: string) => void; installTargets: InstallTarget[];
  runtimeHosts?: Record<string, string | null>;
}) {
  return (
    <div className="flex flex-col divide-y divide-shell-border">
      {apps.map((app) => (
        <AppRow key={app.id} app={app} onInstall={onInstall} installTargets={installTargets} runtimeHost={runtimeHosts[app.id] ?? null} />
      ))}
    </div>
  );
}

/* ------------------------------------------------------------------
   FeatureCard - large featured hero (Editor's Choice) and the
   snap-scroll carousel cards. Full-bleed cover with overlaid meta.
   ------------------------------------------------------------------ */

export function FeatureCard({
  app, onInstall, installTargets, hero, runtimeHost = null,
}: {
  app: CatalogApp;
  onInstall: (id: string) => void;
  installTargets: InstallTarget[];
  hero?: boolean;
  runtimeHost?: string | null;
}) {
  const runtimeHostName = app.installed ? resolveRuntimeHostName(runtimeHost, installTargets) : null;
  return (
    <article
      className={`relative shrink-0 overflow-hidden rounded-3xl border border-shell-border-strong ${hero ? "w-full" : "w-[84%] max-w-[330px]"}`}
      style={{ scrollSnapAlign: "start" }}
    >
      {/* Cover: real photo with gradient fallback + legibility scrim */}
      <div className={`relative ${hero ? "h-52" : "h-44"}`}>
        <StoreCover app={app} />
      </div>
      {hero && (
        <div className="absolute top-3.5 left-4 text-[11px] font-bold uppercase tracking-[0.14em] text-white" style={{ textShadow: "0 1px 3px rgba(0,0,0,0.55)" }}>
          Editor's Choice
        </div>
      )}
      {/* Footer meta - sits over the cover scrim, so use white-on-dark */}
      <div className="absolute inset-x-0 bottom-0 p-3.5 flex items-center gap-3">
        <AppIcon app={app} size={hero ? 56 : 48} />
        <div className="flex-1 min-w-0" style={{ textShadow: "0 1px 3px rgba(0,0,0,0.55)" }}>
          <div className={`${hero ? "text-[17px]" : "text-[15px]"} font-bold text-white leading-tight truncate`}>{app.name}</div>
          <div className="text-[12.5px] text-white/80 leading-tight truncate">
            {subtitleFor(app)}
          </div>
          {runtimeHostName && <div className="mt-1"><HostBadge host={runtimeHostName} /></div>}
        </div>
        <GetButton app={app} onInstall={onInstall} installTargets={installTargets} />
      </div>
    </article>
  );
}

/* ------------------------------------------------------------------
   Carousel - horizontal snap-scroll strip with peek of the next card
   ------------------------------------------------------------------ */

export function Carousel({ children }: { children: React.ReactNode }) {
  return (
    <div
      className="flex gap-3.5 overflow-x-auto px-4 pb-1"
      style={{ scrollSnapType: "x mandatory", scrollbarWidth: "none", WebkitOverflowScrolling: "touch" }}
    >
      {children}
      <div className="shrink-0 w-px" aria-hidden />
    </div>
  );
}

/* Section heading with optional "See all" affordance. */
export function SectionHead({ title, sub, onSeeAll }: { title: string; sub?: string; onSeeAll?: () => void }) {
  return (
    <div className="flex items-end justify-between px-4 mb-2.5">
      <div className="min-w-0">
        {sub && <div className="text-[12px] text-shell-text-secondary leading-tight">{sub}</div>}
        <h2 className="text-[21px] font-bold text-shell-text tracking-[-0.01em] leading-tight truncate">{title}</h2>
      </div>
      {onSeeAll && (
        <button
          type="button"
          onClick={onSeeAll}
          className="shrink-0 text-[14px] font-medium active:opacity-60 transition-opacity"
          style={{ color: "var(--color-accent-strong)" }}
        >
          See all
        </button>
      )}
    </div>
  );
}
