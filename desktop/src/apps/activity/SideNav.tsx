import { ChevronRight, Cpu, List, Play, Server, Zap } from "lucide-react";
import type { KeyboardEvent } from "react";
import { Avatar, PersonRow, SideList, type Tone } from "@/components/look";
import { MUTED } from "./parts";
import type { sectionLines } from "./words";
import type { Menu } from "./use-menu";
import type { Page } from "./types";

export const SECTIONS: { page: Page; name: string; icon: typeof Cpu; tone: Tone }[] = [
  { page: "now", name: "Now", icon: Zap, tone: "blue" },
  { page: "models", name: "Models", icon: Cpu, tone: "purple" },
  { page: "jobs", name: "Jobs", icon: Play, tone: "orange" },
  { page: "devices", name: "Devices", icon: Server, tone: "teal" },
  { page: "programs", name: "Programs", icon: List, tone: "grey" },
];

type Lines = ReturnType<typeof sectionLines>;

function arrows(e: KeyboardEvent<HTMLElement>) {
  const step = e.key === "ArrowDown" ? 1 : e.key === "ArrowUp" ? -1 : 0;
  const next = step > 0 ? e.currentTarget.nextElementSibling : step < 0 ? e.currentTarget.previousElementSibling : null;
  if (next instanceof HTMLElement) {
    e.preventDefault();
    next.focus();
  }
}

/** The side column: the five sections, each with one live line. */
export function SideNav({ page, lines, controller, menu, onChoose }: {
  page: Page; lines: Lines; controller: string; menu: Menu; onChoose: (p: Page) => void;
}) {
  return (
    <SideList title="Activity" className="w-[300px] max-md:w-full">
      <nav aria-label="Activity sections" className="flex flex-col gap-0.5">
        {SECTIONS.map((s) => (
          <PersonRow
            key={s.page} id={s.page} name={s.name} color={s.tone} icon={s.icon}
            status={s.page === "now" ? `Everything on ${controller}` : lines[s.page].long}
            selected={page === s.page}
            onKeyDown={arrows}
            {...menu.bind(() => [{ label: `Open ${s.name}`, action: () => onChoose(s.page) }])}
            onClick={() => onChoose(s.page)}
          />
        ))}
      </nav>
    </SideList>
  );
}

/** The rows of a phone's first page. */
export function PhoneRows({ lines, onChoose }: { lines: Lines; onChoose: (p: Page) => void }) {
  return (
    <nav aria-label="Activity sections" className="divide-y divide-shell-border rounded-[20px] bg-shell-surface px-4">
      {SECTIONS.filter((s) => s.page !== "now").map((s) => {
        const figure = lines[s.page as Exclude<Page, "now">].short;
        return (
          <button
            key={s.page} type="button" onClick={() => onChoose(s.page)}
            aria-label={figure ? `${s.name}, ${figure}` : s.name}
            data-section={s.page}
            className="flex min-h-14 w-full min-w-0 items-center gap-3.5 text-left outline-none focus-visible:ring-2 focus-visible:ring-inset focus-visible:ring-accent"
          >
            <Avatar id={s.page} size={32} icon={s.icon} color={s.tone} />
            <span className="flex-1 text-[15px] font-semibold">{s.name}</span>
            <span className={`max-w-[40%] truncate text-[13px] ${MUTED}`}>{figure}</span>
            <ChevronRight aria-hidden="true" size={16} className={MUTED} />
          </button>
        );
      })}
    </nav>
  );
}
