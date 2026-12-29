import type { KeyboardEvent } from "react";
import { Bot, Calendar, ChevronRight, Repeat, SlidersHorizontal, Sparkles, type LucideIcon } from "lucide-react";
import { PersonRow, SideList, useMenu, type Tone } from "@/components/look";
import type { MemoryData } from "./use-memory-data";
import { overview, sessionsShut, serviceWhere } from "./overview";
import { useSorting } from "./sort-store";
import type { Page } from "./types";
import { plural } from "./words";

export interface Section {
  page: Page; name: string; line: string; icon: LucideIcon; tone: Tone;
}

/** The pages, each with one live line. */
export function useSections(data: MemoryData, admin: boolean): Section[] {
  const sorting = useSorting((s) => s.running);
  const total = data.catalog.data?.total_sessions;
  const agents = data.agents.data;
  const e = data.endpoint.data;
  const all: (Section & { show: boolean })[] = [
    { page: "overview", name: "Overview", line: overview(data, admin).headline, icon: Sparkles, tone: "blue", show: true },
    { page: "sessions", name: "Sessions", icon: Calendar, tone: "purple", show: data.has("catalog") && !sessionsShut(data, admin),
      line: typeof total === "number" ? plural(total, "session", "sessions") : "Search and read by day" },
    { page: "how", name: "How it works", icon: Repeat, tone: "teal", show: data.has("pipeline"),
      line: sorting ? "Sorting now" : "Sorting into sessions" },
    { page: "agents", name: "Agents", icon: Bot, tone: "orange", show: true,
      line: agents ? plural(agents.length, "agent", "agents") : "What each one keeps" },
    { page: "settings", name: "Settings", icon: SlidersHorizontal, tone: "grey", show: true,
      line: e ? serviceWhere(e.url, e.is_local) : "Model and service" },
  ];
  return all.filter((s) => s.show);
}

function arrows(e: KeyboardEvent<HTMLElement>) {
  const step = e.key === "ArrowDown" ? "nextElementSibling" : e.key === "ArrowUp" ? "previousElementSibling" : null;
  const next = step && e.currentTarget.parentElement?.[step]?.querySelector("button");
  if (next) {
    e.preventDefault();
    next.focus();
  }
}

function Item({ section: s, selected, opens, onChoose, onRefresh }: {
  section: Section; selected: boolean; opens: boolean; onChoose: (p: Page) => void; onRefresh: () => void;
}) {
  const menu = useMenu(() => [
    { label: `Open ${s.name}`, action: () => onChoose(s.page) },
    { label: "Refresh", action: onRefresh },
  ]);
  return (
    <div className="relative" {...menu.bind}>
      <PersonRow id={s.page} data-section={s.page} name={s.name} status={s.line} color={s.tone} icon={s.icon}
        selected={selected} onKeyDown={arrows} onClick={() => onChoose(s.page)} />
      {opens && <ChevronRight aria-hidden="true" size={16} className="pointer-events-none absolute right-3 top-1/2 -translate-y-1/2 text-shell-text/70" />}
      {menu.node}
    </div>
  );
}

export function SideNav({ sections, page, onChoose, onRefresh }: {
  /** Null on a phone, where a row opens its page. */
  sections: Section[]; page: Page | null; onChoose: (p: Page) => void; onRefresh: () => void;
}) {
  return (
    <SideList title="Memory" className="w-[300px] max-md:w-full">
      <nav aria-label="Memory sections" className="flex flex-col gap-0.5">
        {sections.map((s) => (
          <Item key={s.page} section={s} selected={page === s.page} opens={page === null} onChoose={onChoose} onRefresh={onRefresh} />
        ))}
      </nav>
    </SideList>
  );
}
