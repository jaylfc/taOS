import { useEffect, useRef, type KeyboardEvent } from "react";
import { ChevronRight, ExternalLink } from "lucide-react";
import { PillButton, SideItem, SideList, useMenu } from "@/components/look";
import { cn } from "@/lib/utils";
import { search, type Hit, type PageEntry, type PageId } from "./catalogue";

function PageRow({ page, selected, phone, onOpen }: { page: PageEntry; selected: boolean; phone: boolean; onOpen: () => void }) {
  const { bind, node } = useMenu(() => [{ label: `Open ${page.title}`, icon: <ExternalLink size={14} />, action: onOpen }]);
  return (
    <div {...bind} className="relative">
      <SideItem icon={page.icon} label={page.title} selected={selected} onClick={onOpen} data-page={page.id}
        className={cn(phone && "h-[50px] rounded-none px-0 font-semibold [&>svg]:size-[21px] [&>svg]:text-accent-strong")} />
      {phone && <ChevronRight aria-hidden="true" size={17} className="pointer-events-none absolute right-0 top-1/2 -translate-y-1/2 text-shell-text/70" />}
      {node}
    </div>
  );
}

/** The side column, or the whole first page of a phone: title, search and the
 *  pages in groups; while something is typed, what was found. */
export function SettingsNav({ pages, admin, current, phone, query, onQuery, onOpen, rightsFailed, onRetryRights, focusPage }: {
  pages: PageEntry[];
  admin: boolean;
  current: PageId | null;
  phone: boolean;
  query: string;
  onQuery: (query: string) => void;
  onOpen: (page: PageId, setting?: string) => void;
  rightsFailed: boolean;
  onRetryRights: () => void;
  /** The row that gets the focus when the list comes back. */
  focusPage: PageId | null;
}) {
  const nav = useRef<HTMLElement>(null);
  const searching = query.trim() !== "";
  const hits = searching ? search(query, pages, admin) : [];
  const groups = [...new Set(pages.map((p) => p.group))];

  useEffect(() => {
    if (focusPage) nav.current?.querySelector<HTMLElement>(`[data-page="${focusPage}"]`)?.focus();
    // only when the list appears
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  const openHit = (hit: Hit) => {
    onQuery("");
    onOpen(hit.page.id, hit.setting);
  };

  const onKeyDown = (e: KeyboardEvent<HTMLElement>) => {
    const at = e.target as HTMLElement;
    const field = nav.current?.querySelector<HTMLInputElement>('input[type="search"]') ?? null;
    if (at === field && e.key === "Enter" && hits[0] && !e.nativeEvent.isComposing) {
      e.preventDefault();
      openHit(hits[0]);
      return;
    }
    if (!["ArrowDown", "ArrowUp", "Home", "End"].includes(e.key)) return;
    const rows = [...(nav.current?.querySelectorAll<HTMLElement>("[data-page], [data-hit]") ?? [])];
    const from = rows.indexOf(at);
    if (from < 0 && at !== field) return;
    if (at === field && e.key !== "ArrowDown") return;
    e.preventDefault();
    if (e.key === "ArrowUp" && from === 0) {
      field?.focus();
      return;
    }
    const to = e.key === "Home" ? 0 : e.key === "End" ? rows.length - 1 : from + (e.key === "ArrowDown" ? 1 : -1);
    rows[Math.min(rows.length - 1, to)]?.focus();
  };

  return (
    <nav ref={nav} aria-label="Settings sections" onKeyDown={onKeyDown} className={cn("h-full", phone ? "w-full" : "shrink-0")}>
      <SideList title="Settings" query={query} onQueryChange={onQuery} searchLabel="Search settings"
        className={phone ? "w-full bg-shell-bg px-4" : "w-[272px] bg-shell-surface/50"}>
        {rightsFailed && (
          <div role="alert" className="mb-2 flex flex-col items-start gap-2 rounded-2xl bg-shell-surface p-3 text-[13px] text-warning-text">
            Could not check who is signed in, so some pages are hidden.
            <PillButton onClick={onRetryRights}>Try again</PillButton>
          </div>
        )}
        {searching ? (
          <div role="group" aria-label="Search results" className="flex flex-col gap-0.5">
            <p role="status" className="sr-only">{hits.length === 1 ? "1 result" : `${hits.length} results`}</p>
            {hits.length === 0 && (
              <p className="m-0 px-2.5 py-2 text-sm text-shell-text/70 [overflow-wrap:anywhere]">Nothing found for "{query.trim()}".</p>
            )}
            {hits.map((hit) => (
              <button
                key={hit.key}
                type="button"
                data-hit=""
                aria-label={hit.setting ? `${hit.title}, in ${hit.page.title}` : `${hit.title}, page`}
                onClick={() => openHit(hit)}
                className="flex min-h-11 w-full shrink-0 items-center gap-[11px] rounded-xl px-2.5 py-1.5 text-left outline-none hover:bg-shell-surface-hover focus-visible:bg-shell-surface-hover focus-visible:ring-2 focus-visible:ring-inset focus-visible:ring-accent"
              >
                <hit.page.icon aria-hidden="true" size={19} strokeWidth={1.8} className="shrink-0 text-shell-text/70" />
                <span className="min-w-0">
                  <span className="block truncate text-sm font-medium">{hit.title}</span>
                  {hit.setting && <span className="block truncate text-xs text-shell-text/70">{hit.page.title}</span>}
                </span>
              </button>
            ))}
          </div>
        ) : (
          groups.map((group) => (
            <div key={group} role="group" aria-label={group} className={phone ? "mb-3" : "mb-2"}>
              <h3 className={cn("m-0 px-2.5 text-[13px] font-semibold text-shell-text/70", phone ? "pb-1.5" : "pb-1 pt-1.5")}>{group}</h3>
              <div className={cn("flex flex-col", phone ? "divide-y divide-shell-border rounded-[20px] bg-shell-surface px-4" : "gap-px")}>
                {pages.filter((p) => p.group === group).map((page) => (
                  <PageRow key={page.id} page={page} selected={page.id === current} phone={phone} onOpen={() => onOpen(page.id)} />
                ))}
              </div>
            </div>
          ))
        )}
      </SideList>
    </nav>
  );
}
