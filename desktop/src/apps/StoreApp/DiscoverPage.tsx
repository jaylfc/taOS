import type { CatalogApp } from "./types";
import { PillButton } from "@/components/look";
import { AppIcon, StoreCover } from "./AppIcon";
import { AppRow, RowGrid } from "./AppRow";
import { GetButton } from "./GetButton";
import { InstallStatus } from "./InstallStatus";
import { useRowMenu } from "./row-menu";
import { useAppMenu } from "./use-app-menu";
import { useStore } from "./store-context";
import { sectionOf, type SectionId } from "./sections";
import { line } from "./words";

const SUBSCRIPTIONS = ["sonarr", "radarr", "qbittorrent", "sabnzbd", "homebridge", "adguard-home", "uptime-kuma", "nextcloud"];

/** The featured app: icon, name, one line, Get, Look closer and its picture. */
function Hero({ app, target, phone }: { app: CatalogApp; target: string; phone: boolean }) {
  const store = useStore();
  const { bind, menu } = useRowMenu(useAppMenu(app, target, store.openApp));
  if (phone) {
    return (
      <article {...bind} aria-label={`Featured: ${app.name}`} className="relative h-[210px] shrink-0 overflow-hidden rounded-[22px] border border-shell-border bg-shell-bg-deep">
        <StoreCover app={app} />
        {/* the ground under the words: solid first, since the card colour lets the picture through */}
        <div aria-hidden className="absolute inset-0 bg-linear-to-t from-shell-bg-deep from-30% to-transparent to-75%" />
        <div className="absolute inset-x-4 bottom-3 flex items-center gap-3">
          <AppIcon app={app} size={48} />
          <button type="button" aria-label={app.name} onClick={() => store.openApp(app, target)} className="flex min-h-11 min-w-0 flex-1 flex-col justify-center rounded-lg text-left">
            <span className="max-w-full truncate text-[17px] font-semibold text-shell-text">{app.name}</span>
            <span className="max-w-full truncate text-[13px] text-shell-text/70">{line(app)}</span>
          </button>
          <GetButton app={app} target={target} primary />
        </div>
        {menu}
      </article>
    );
  }
  return (
    <article {...bind} aria-label={`Featured: ${app.name}`} className="flex h-[262px] shrink-0 overflow-hidden rounded-3xl bg-shell-surface">
      <div className="flex w-[392px] max-w-[60%] shrink-0 flex-col justify-center gap-5 px-7">
        <AppIcon app={app} size={64} />
        <div className="flex min-w-0 flex-col gap-1">
          <h2 className="m-0 truncate text-[32px] font-bold leading-[38px] tracking-tight text-shell-text">{app.name}</h2>
          <p className="m-0 line-clamp-2 text-[15px] leading-[21px] text-shell-text/70">{line(app)}</p>
          <InstallStatus appId={app.id} />
        </div>
        <div className="flex gap-2">
          <GetButton app={app} target={target} primary />
          <PillButton accessibleName={`Look closer at ${app.name}`} onClick={() => store.openApp(app, target)} className="h-[30px]">Look closer</PillButton>
        </div>
      </div>
      <div className="relative mt-6 min-w-0 flex-1">
        <StoreCover app={app} className="rounded-tl-[14px]" />
      </div>
      {menu}
    </article>
  );
}

export function DiscoverPage({ apps, target, phone, onGoto }: {
  /** Already narrowed by the device and backend filters. */
  apps: CatalogApp[];
  target: string;
  phone: boolean;
  onGoto: (s: SectionId) => void;
}) {
  const hero = apps.find((a) => a.id === "comfyui") ?? apps.find((a) => a.coverImage) ?? apps[0];
  const byStars = (list: CatalogApp[]) => [...list].sort((a, b) => (b.stars ?? 0) - (a.stars ?? 0));
  const shelves: Array<{ title: string; section: SectionId; apps: CatalogApp[] }> = [
    // apps only: "See all" leads to Apps, which holds no agents, models or plugins
    { title: "Popular", section: "apps", apps: byStars(apps.filter((a) => (a.stars ?? 0) > 0 && sectionOf(a) === "apps")).slice(0, 6) },
    { title: "Replace your subscriptions", section: "apps", apps: SUBSCRIPTIONS.flatMap((id) => apps.filter((a) => a.id === id)) },
    { title: "Build agents with", section: "agents", apps: byStars(apps.filter((a) => sectionOf(a) === "agents")).slice(0, 6) },
    { title: "Plugins and tools", section: "plugins", apps: apps.filter((a) => sectionOf(a) === "plugins" || sectionOf(a) === "mcp").slice(0, 6) },
  ];

  /* A shelf of two kinds offers each kind's own list: neither section holds both. */
  const more = (s: (typeof shelves)[number]): Array<{ label: string; name?: string; section: SectionId }> => {
    const kinds = new Set(s.apps.map(sectionOf));
    if (s.section === "plugins" && kinds.has("mcp")) {
      const mcp = { label: "All MCP servers", section: "mcp" as const };
      return kinds.has("plugins") ? [{ label: "All plugins", section: "plugins" }, mcp] : [mcp];
    }
    return [{ label: "See all", name: `See all: ${s.title}`, section: s.section }];
  };

  if (!hero) {
    return <p className="py-16 text-center text-sm text-shell-text/70">Nothing to show yet. Try a different device filter.</p>;
  }
  return (
    <div className="flex flex-col gap-6">
      <Hero app={hero} target={target} phone={phone} />
      {shelves.filter((s) => s.apps.length > 0).map((s) => (
        <section key={s.title} aria-label={s.title} className="flex flex-col">
          <div className="flex min-h-9 flex-wrap items-center gap-x-3">
            <h2 className="m-0 min-w-0 flex-1 text-[17px] font-semibold tracking-tight text-shell-text">{s.title}</h2>
            {more(s).map((m) => (
              <button key={m.label} type="button" aria-label={m.name} onClick={() => onGoto(m.section)} className="shrink-0 rounded-full px-2 py-1 text-[13px] font-semibold text-accent-strong outline-none focus-visible:ring-2 focus-visible:ring-accent max-md:min-h-11">
                {m.label}
              </button>
            ))}
          </div>
          {phone ? s.apps.map((a) => <AppRow key={a.id} app={a} target={target} />) : <RowGrid apps={s.apps} target={target} />}
        </section>
      ))}
    </div>
  );
}
