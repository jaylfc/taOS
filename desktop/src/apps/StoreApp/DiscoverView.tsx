import { useState } from "react";
import { Check, Loader2, Star } from "lucide-react";
import type { CatalogApp, InstallTarget } from "./types";
import { AppIcon, StoreCover } from "./AppIcon";
import { FRAMEWORK_ITEMS, formatStars } from "./discover-data";

/* ------------------------------------------------------------------
   RichCard -- hero-row cards with cover + logo + stars
   ------------------------------------------------------------------ */

function RichCard({
  app, onInstall, installTargets,
}: {
  app: CatalogApp;
  onInstall: (id: string) => void;
  installTargets: InstallTarget[];
}) {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const handleGet = async () => {
    if (app.installed) return;
    setBusy(true); setError(null);
    try {
      // Read the current install target at click time so it tracks the device
      // selection, rather than a value captured at mount.
      const target = installTargets[0]?.name ?? "local";
      const res = await fetch("/api/store/install-v2", { method: "POST", headers: { "Content-Type": "application/json", Accept: "application/json" }, body: JSON.stringify({ app_id: app.id, target_remote: target }) });
      if (!res.ok) { let msg = `Install failed (${res.status})`; try { const err = await res.json(); if (err?.error) msg = String(err.error); } catch { /* ignore */ } setError(msg); setBusy(false); return; }
      onInstall(app.id);
    } catch (e) { setError(e instanceof Error ? e.message : "Network error"); }
    setBusy(false);
  };

  const isFramework = app.type === "agent-framework";

  const handleOpen = () => {
    if (isFramework) {
      // Agent frameworks have no standalone window -- deploying/using one
      // happens from the Agents app's deploy flow.
      window.dispatchEvent(new CustomEvent("taos:open-app", { detail: { app: "agents" } }));
      return;
    }
    // Future: launch the app window
  };

  return (
    <div className="flex flex-col rounded-2xl border border-shell-border bg-shell-surface/60 overflow-hidden shrink-0" style={{ width: 264 }}>
      {/* Cover: real photo with gradient fallback */}
      <div className="h-28 relative shrink-0 overflow-hidden">
        <StoreCover app={app} />
        <span className="absolute top-2 left-2 text-[10px] font-bold tracking-wide uppercase px-2 py-0.5 rounded-full bg-black/40 backdrop-blur-sm text-white/80">
          {app.category || app.type}
        </span>
      </div>
      {/* Meta */}
      <div className="flex flex-col gap-2 p-3 flex-1">
        <div className="flex items-center gap-2.5">
          <AppIcon app={app} size={40} />
          <div>
            <div className="flex items-center gap-2">
              <div className="text-[14px] font-semibold text-shell-text leading-snug">{app.name}</div>
            </div>
            <div className="text-[11.5px] text-shell-text-tertiary">{app.tagline ?? (app.category || app.type)}</div>
          </div>
        </div>
        <p className="text-[12px] text-shell-text-secondary leading-relaxed flex-1">{app.description}</p>
        {error && <div className="text-[10px] text-red-300">{error}</div>}
        <div className="flex items-center justify-between">
          {app.installed
            ? <span className="flex items-center gap-1 text-[11.5px] text-emerald-400 font-semibold"><Check className="w-3 h-3" /> Installed</span>
            : app.stars
              ? <span className="flex items-center gap-1 text-[11.5px] text-shell-text-tertiary"><Star className="w-3 h-3 fill-amber-400 text-amber-400" />{formatStars(app.stars)}</span>
              : <span />}
          <button
            type="button"
            onClick={app.installed ? handleOpen : handleGet}
            disabled={busy}
            className="px-4 py-1.5 rounded-full bg-shell-surface-active text-shell-text text-[12px] font-bold hover:bg-white/10 transition-colors"
          >
            {busy ? <Loader2 className="w-3 h-3 animate-spin" /> : app.installed ? (isFramework ? "Deploy in Agents" : "Open") : "Get"}
          </button>
        </div>
      </div>
    </div>
  );
}

/* ------------------------------------------------------------------
   SubscriptionRow -- compact 2-col list for "Replace your subs"
   ------------------------------------------------------------------ */

function SubscriptionRow({
  app, onInstall, installTargets,
}: {
  app: CatalogApp;
  onInstall: (id: string) => void;
  installTargets: InstallTarget[];
}) {
  const [busy, setBusy] = useState(false);

  const handleGet = async () => {
    if (app.installed) return;
    setBusy(true);
    try {
      const res = await fetch("/api/store/install-v2", { method: "POST", headers: { "Content-Type": "application/json", Accept: "application/json" }, body: JSON.stringify({ app_id: app.id, target_remote: installTargets[0]?.name ?? "local" }) });
      if (res.ok) onInstall(app.id);
    } catch { /* ignore */ }
    setBusy(false);
  };

  return (
    <div className="flex items-center gap-3 px-2.5 py-2.5 rounded-xl hover:bg-shell-surface transition-colors">
      <AppIcon app={app} size={44} />
      <div className="flex-1 min-w-0">
        <div className="text-[13.5px] font-semibold text-shell-text">{app.name}</div>
        <div className="text-[11.5px] text-shell-text-tertiary">
          {app.tagline ?? (app.category || app.type)}
          {app.stars ? ` · ★ ${formatStars(app.stars)}` : ""}
        </div>
      </div>
      {app.installed
        ? <span className="flex items-center gap-1 text-[11.5px] text-emerald-400 font-semibold ml-auto"><Check className="w-3 h-3" /> Installed</span>
        : <button
            type="button"
            onClick={handleGet}
            disabled={busy}
            className="ml-auto px-4 py-1.5 rounded-full bg-shell-surface-active text-shell-text text-[12px] font-bold hover:bg-white/10 transition-colors"
          >
            {busy ? <Loader2 className="w-3 h-3 animate-spin" /> : "Get"}
          </button>}
    </div>
  );
}

/* ------------------------------------------------------------------
   HeroFeatured
   ------------------------------------------------------------------ */

function HeroFeatured({ app, onInstall, installTargets }: { app: CatalogApp; onInstall: (id: string) => void; installTargets: InstallTarget[] }) {
  const [busy, setBusy] = useState(false);

  const handleGet = async () => {
    if (app.installed) return;
    setBusy(true);
    try {
      const res = await fetch("/api/store/install-v2", { method: "POST", headers: { "Content-Type": "application/json", Accept: "application/json" }, body: JSON.stringify({ app_id: app.id, target_remote: installTargets[0]?.name ?? "local" }) });
      if (res.ok) onInstall(app.id);
    } catch { /* ignore */ }
    setBusy(false);
  };

  return (
    <div className="relative h-56 rounded-2xl overflow-hidden border border-shell-border-strong flex items-end">
      {/* Real photo cover with gradient fallback */}
      <StoreCover app={app} />
      {/* Left-to-right scrim that anchors the text column */}
      <div className="absolute inset-0" style={{ background: "linear-gradient(90deg,rgba(10,10,12,0.84) 0%,rgba(10,10,12,0.45) 55%,rgba(10,10,12,0) 100%)" }} />
      <div className="relative p-7" style={{ maxWidth: "62%" }}>
        <div className="text-[11px] font-bold tracking-widest uppercase mb-2" style={{ color: "var(--color-accent)" }}>
          Featured · Editor's Choice
        </div>
        <h2 className="text-[28px] font-extrabold text-shell-text leading-tight tracking-tight">{app.name}</h2>
        <p className="text-[13.5px] text-shell-text-secondary mt-2 leading-relaxed">{app.description}</p>
        <div className="flex items-center gap-3 mt-4">
          <AppIcon app={app} size={48} className="shadow-[0_8px_24px_rgba(0,0,0,0.4)]" />
          <button type="button" onClick={handleGet} disabled={busy || app.installed} className="px-5 py-2 rounded-full text-[13px] font-bold text-white transition-colors" style={{ background: "var(--color-accent)" }}>
            {busy ? <Loader2 className="w-3.5 h-3.5 animate-spin" /> : app.installed ? "Installed" : "Get"}
          </button>
          <button type="button" className="px-5 py-2 rounded-full text-[13px] font-bold text-shell-text bg-shell-surface-active hover:bg-white/10 transition-colors">
            Preview
          </button>
        </div>
      </div>
    </div>
  );
}

/* ------------------------------------------------------------------
   DiscoverView -- the main landing layout
   ------------------------------------------------------------------ */

export function DiscoverView({
  apps, onInstall, installTargets,
}: {
  apps: CatalogApp[];
  onInstall: (id: string) => void;
  installTargets: InstallTarget[];
}) {
  // Hero: first image-gen app with a cover, or comfyui
  const hero = apps.find((a) => a.id === "comfyui") ?? apps.find((a) => a.cover) ?? apps[0];

  // Popular: homelab apps with stars, top 4 by stars
  const popular = [...apps]
    .filter((a) => a.stars !== undefined && a.stars > 0)
    .sort((a, b) => (b.stars ?? 0) - (a.stars ?? 0))
    .slice(0, 6);

  // Subscriptions: curated homelab list
  const subsIds = ["sonarr", "radarr", "qbittorrent", "sabnzbd", "homebridge", "adguard-home", "uptime-kuma", "nextcloud"];
  const subscriptions = subsIds.map((id) => apps.find((a) => a.id === id)).filter(Boolean) as CatalogApp[];

  // Frameworks
  const frameworkApps = apps.filter((a) => a.type === "agent-framework" || a.category === "agent-framework");

  const SectionHeader = ({ title, action }: { title: string; action?: string }) => (
    <div className="flex items-baseline justify-between mb-3">
      <h3 className="text-[18px] font-bold text-shell-text tracking-tight">{title}</h3>
      {action && <button type="button" className="text-[12.5px] text-accent hover:text-shell-text-secondary transition-colors">{action}</button>}
    </div>
  );

  return (
    <div className="flex flex-col gap-7 pb-8">
      {/* Hero */}
      {hero && <HeroFeatured app={hero} onInstall={onInstall} installTargets={installTargets} />}

      {/* Popular this week */}
      {popular.length > 0 && (
        <section>
          <SectionHeader title="Popular this week" action="See all" />
          <div className="flex gap-4 overflow-x-auto pb-2" style={{ scrollbarWidth: "none" }}>
            {popular.map((app) => (
              <RichCard
                key={app.id}
                app={app}
                onInstall={onInstall}
                installTargets={installTargets}
              />
            ))}
          </div>
        </section>
      )}

      {/* Replace your subscriptions */}
      {subscriptions.length > 0 && (
        <section>
          <SectionHeader title="Replace your subscriptions" action="See all" />
          <div className="grid grid-cols-2 gap-x-6 gap-y-1">
            {subscriptions.map((app) => (
              <SubscriptionRow key={app.id} app={app} onInstall={onInstall} installTargets={installTargets} />
            ))}
          </div>
        </section>
      )}

      {/* Build agents with */}
      {(frameworkApps.length > 0 || FRAMEWORK_ITEMS.length > 0) && (
        <section>
          <SectionHeader title="Build agents with" action="See all" />
          <div className="grid grid-cols-2 gap-x-6 gap-y-1">
            {FRAMEWORK_ITEMS.map((fw) => {
              const catalogApp = apps.find((a) => a.id === fw.id);
              const isInstalled = catalogApp?.installed ?? fw.installed ?? false;
              return (
                <div key={fw.id} className="flex items-center gap-3 px-2.5 py-2.5 rounded-xl hover:bg-shell-surface transition-colors">
                  <div className="w-11 h-11 rounded-xl flex items-center justify-center shrink-0 text-white text-lg font-bold" style={fw.iconStyle}>
                    {fw.iconChar}
                  </div>
                  <div className="flex-1 min-w-0">
                    <div className="text-[13.5px] font-semibold text-shell-text">{fw.name}</div>
                    <div className="text-[11.5px] text-shell-text-tertiary">
                      {fw.sub}{fw.stars ? ` · ★ ${formatStars(fw.stars)}` : ""}
                    </div>
                  </div>
                  {isInstalled
                    ? <span className="flex items-center gap-1 text-[11.5px] text-emerald-400 font-semibold ml-auto"><Check className="w-3 h-3" /> Installed</span>
                    : <button type="button" className="ml-auto px-4 py-1.5 rounded-full bg-shell-surface-active text-shell-text text-[12px] font-bold hover:bg-white/10 transition-colors">Get</button>}
                </div>
              );
            })}
          </div>
        </section>
      )}
    </div>
  );
}
