import { useState } from "react";
import { ChevronDown } from "lucide-react";
import { PillTabs } from "@/components/look";
import { ContextMenu } from "@/components/ContextMenu";
import type { Tab } from "./url";

const LABEL: Record<Tab, string> = {
  workspace: "Overview", board: "Board", messages: "Messages", files: "Files", lists: "Lists",
  decisions: "Decisions", routines: "Routines", tasks: "Tasks", canvas: "Canvas", members: "Members",
  activity: "Activity", community: "Community",
};
const MAIN: Tab[] = ["workspace", "board", "messages", "files", "lists", "decisions", "routines"];
const MORE: Tab[] = ["tasks", "canvas", "members", "activity", "community"];
const entry = (t: Tab) => ({ id: t, label: LABEL[t], panelId: `workspace-tabpanel-${t}` });

/** The project's tabs. A wide window keeps the rarer ones under More; a phone
 *  has them all in one bar that scrolls. */
export function ProjectTabs({ active, onSelect, phone }: { active: Tab; onSelect: (t: Tab) => void; phone?: boolean }) {
  const [at, setAt] = useState<{ x: number; y: number; from: HTMLElement } | null>(null);
  const select = (id: string) => onSelect(id as Tab);
  if (phone) {
    return (
      <div data-testid="workspace-tab-pills-scroller" className="flex min-w-0">
        <PillTabs id="workspace" label="Project" tabs={[...MAIN, ...MORE].map(entry)} active={active} onSelect={select} />
      </div>
    );
  }
  const shown = MORE.includes(active) ? [...MAIN, active] : MAIN;
  return (
    <div className="flex min-w-0 items-center gap-2">
      <PillTabs id="workspace" label="Project" tabs={shown.map(entry)} active={active} onSelect={select} className="min-w-0 shrink" />
      <button
        type="button"
        aria-haspopup="menu"
        aria-expanded={!!at}
        onClick={(e) => {
          const box = e.currentTarget.getBoundingClientRect();
          setAt({ x: box.left, y: box.bottom + 6, from: e.currentTarget });
        }}
        className="flex h-9 shrink-0 items-center gap-1 rounded-full bg-shell-surface-active px-3.5 text-[13px] font-semibold text-shell-text/70 outline-none hover:text-shell-text focus-visible:ring-2 focus-visible:ring-accent"
      >
        More
        <ChevronDown aria-hidden="true" size={14} />
      </button>
      {at && (
        <ContextMenu
          x={at.x}
          y={at.y}
          items={MORE.map((t) => ({ label: LABEL[t], action: () => onSelect(t) }))}
          onClose={() => { at.from.focus(); setAt(null); }}
        />
      )}
    </div>
  );
}
