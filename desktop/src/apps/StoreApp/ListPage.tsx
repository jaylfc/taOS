import { useState } from "react";
import { PillButton } from "@/components/look";
import { getApp } from "@/registry/app-registry";
import type { CatalogApp } from "./types";
import { RowGrid } from "./AppRow";
import { TaosAppsSection } from "./TaosAppsSection";
import { ImportAppButton } from "./ImportAppButton";
import { IncompatibleToggle } from "./IncompatibleToggle";
import { APP_CHIPS, SECTIONS, chipOf, sectionOf, type SectionId } from "./sections";

export interface OptionalEntry { id: string; version: string; installed: boolean; update_available: boolean }

function emptyWords(section: SectionId, query: string) {
  if (query) return `No matches for “${query}”`;
  if (section === "updates") return "You’re all up to date";
  if (section === "installed") return "Nothing installed yet";
  return "No apps in this category";
}

/** taOS's own apps that get their newer version with the system update. */
function CoreUpdates({ entries }: { entries: OptionalEntry[] }) {
  return (
    <section aria-label="taOS Apps" className="flex flex-col gap-2">
      <h3 className="m-0 text-[15px] font-semibold text-shell-text">taOS Apps</h3>
      <ul className="m-0 list-none divide-y divide-shell-border rounded-[20px] bg-shell-surface px-[18px]">
        {entries.map((e) => (
          <li key={e.id} className="flex min-h-14 flex-wrap items-center gap-x-3 gap-y-1 py-2">
            <span className="text-sm font-semibold text-shell-text">{getApp(e.id)?.name ?? e.id}</span>
            <span className="text-xs text-shell-text/70">{e.version}</span>
            <span className="rounded-full bg-shell-surface-active px-2 py-0.5 text-[11px] font-semibold text-shell-text">Core</span>
            <span className="ml-auto text-xs font-medium text-shell-hue-orange">Included in next system update</span>
          </li>
        ))}
      </ul>
    </section>
  );
}

/** A section of the catalogue: title, the few narrower lists, and rows. */
export function ListPage({ section, query, apps, incompatible, optional, target, phone, onGoto }: {
  section: SectionId;
  /** Set while searching. */
  query: string;
  apps: CatalogApp[];
  incompatible: CatalogApp[];
  optional: OptionalEntry[];
  target: string;
  phone: boolean;
  onGoto: (s: SectionId) => void;
}) {
  const [chip, setChip] = useState("all");
  const meta = SECTIONS.find((s) => s.id === section)!;
  const chips = section === "apps" && !query ? APP_CHIPS.filter((c) => [...apps, ...incompatible].some((a) => chipOf(a) === c.id)) : [];
  const picked = chips.find((c) => c.id === chip);
  const rows = picked ? apps.filter((a) => chipOf(a) === picked.id) : apps;
  const unfit = picked ? incompatible.filter((a) => chipOf(a) === picked.id) : incompatible;
  const core = section === "updates" ? optional.filter((e) => e.installed && e.update_available) : [];
  const rowProps = { target, canRemove: !phone && section !== "discover", showVersion: section === "updates" };
  // Installed is grouped by section and Apps by category, everything else is one list.
  const named = (list: Array<{ id: string; label: string }>, of: (a: CatalogApp) => string) =>
    list.map((g) => [g.label, rows.filter((a) => of(a) === g.id)] as [string, CatalogApp[]]).filter(([, l]) => l.length > 0);
  const groups: Array<[string, CatalogApp[]]> = query ? [["", rows]]
    : section === "installed" ? named(SECTIONS, sectionOf)
    : section === "apps" && !picked ? named(APP_CHIPS, chipOf)
    : [["", rows]];

  return (
    <div className="flex flex-col gap-4">
      {section === "apps" && !query && <TaosAppsSection />}
      <div className="flex flex-wrap items-end gap-x-3 gap-y-2">
        <h2 className="m-0 min-w-0 truncate text-2xl font-bold tracking-tight text-shell-text">{query ? `Results for “${query}”` : meta.label}</h2>
        {rows.length > 0 && <span className="pb-1 text-[13px] tabular-nums text-shell-text/70">{rows.length} shown</span>}
        {section === "apps" && !query && <div className="ml-auto max-md:ml-0"><ImportAppButton /></div>}
      </div>
      {!query && meta.blurb && <p className="-mt-2 mb-0 text-sm text-shell-text/70">{meta.blurb}</p>}
      {chips.length > 0 && (
        <div role="group" aria-label="Narrow the list" className="flex flex-wrap gap-2">
          {[{ id: "all", label: "All" }, ...chips].map((c) => (
            <PillButton key={c.id} aria-pressed={chip === c.id} variant={chip === c.id ? "primary" : "tint"} className="h-[30px]" onClick={() => setChip(c.id)}>
              {c.label}
            </PillButton>
          ))}
        </div>
      )}
      {core.length > 0 && <CoreUpdates entries={core} />}
      {rows.length === 0 && core.length === 0 ? (
        <div className="flex flex-col items-center gap-3 py-16 text-center">
          <p className="m-0 max-w-full text-sm text-shell-text/70 [overflow-wrap:anywhere]">
            {section === "models" && !query
              ? <>No models cached. <b>taOSmd</b> handles memory by default on every agent.</>
              : emptyWords(section, query)}
          </p>
          <PillButton onClick={() => onGoto("discover")}>Browse Discover</PillButton>
        </div>
      ) : (
        groups.map(([label, list]) => (
          <section key={label || "all"} aria-label={label || meta.label}>
            {label && <h3 className="m-0 pt-2 text-base font-semibold text-shell-text">{label}</h3>}
            <RowGrid apps={list} {...rowProps} />
          </section>
        ))
      )}
      {unfit.length > 0 && (
        <IncompatibleToggle count={unfit.length} compatibleCount={rows.length}>
          <RowGrid apps={unfit} {...rowProps} />
        </IncompatibleToggle>
      )}
    </div>
  );
}
