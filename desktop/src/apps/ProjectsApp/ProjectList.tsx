import { useState } from "react";
import { ExternalLink, PanelLeftClose, PanelLeftOpen, Plus } from "lucide-react";
import type { Project } from "@/lib/projects";
import { RoundButton, SideList, useMenu } from "@/components/look";
import { cn } from "@/lib/utils";
import { CreateProjectDialog } from "./CreateProjectDialog";
import { ProjectMark } from "./shell/ProjectMark";

type Props = {
  projects: Project[];
  selectedId: string | null;
  onSelect: (id: string) => void;
  onCreated: () => void;
  onOpenInNewWindow?: (id: string) => void;
  collapsed?: boolean;
  onToggleCollapse?: () => void;
  /** Questions waiting for an answer, by project id. */
  waiting?: Record<string, number>;
  loading?: boolean;
};

const RING = "outline-none focus-visible:ring-2 focus-visible:ring-inset focus-visible:ring-accent";

function ProjectRow({ project: p, selected, waiting, onSelect, onOpenInNewWindow }: {
  project: Project;
  selected: boolean;
  waiting: number;
  onSelect: (id: string) => void;
  onOpenInNewWindow?: (id: string) => void;
}) {
  const menu = useMenu(() => [
    { label: "Open", action: () => onSelect(p.id) },
    ...(onOpenInNewWindow ? [{ label: "Open in new window", action: () => onOpenInNewWindow(p.id) }] : []),
  ]);
  return (
    <li className="group relative" {...menu.bind}>
      <button
        type="button"
        aria-label={waiting ? `${p.name}, ${waiting} waiting for you` : p.name}
        aria-current={selected ? "true" : undefined}
        onClick={() => onSelect(p.id)}
        className={cn("flex w-full min-w-0 items-center gap-3 rounded-[14px] px-2.5 py-2 text-left max-md:py-2.5", selected ? "bg-accent-soft" : "hover:bg-shell-surface-hover", RING)}
      >
        <ProjectMark id={p.id} />
        <span className="flex min-w-0 flex-1 flex-col">
          <span className="truncate text-sm font-semibold max-md:text-[15px]">{p.name}</span>
          <span className="truncate text-[13px] text-shell-text/70">{p.description || p.slug}</span>
        </span>
        {waiting > 0 && (
          <span aria-hidden="true" className="h-[18px] min-w-[18px] shrink-0 rounded-full bg-accent px-1 text-center text-[11px] font-bold leading-[18px] text-on-accent">{waiting}</span>
        )}
      </button>
      {onOpenInNewWindow && (
        <RoundButton
          icon={ExternalLink}
          label={`Open ${p.name} in a new window`}
          onClick={() => onOpenInNewWindow(p.id)}
          className="absolute right-9 top-1/2 size-8 -translate-y-1/2 opacity-0 focus-visible:opacity-100 group-hover:opacity-100"
        />
      )}
      {menu.node}
    </li>
  );
}

export function ProjectList({ projects, selectedId, onSelect, onCreated, onOpenInNewWindow, collapsed, onToggleCollapse, waiting = {}, loading }: Props) {
  const [dialogOpen, setDialogOpen] = useState(false);
  const [query, setQuery] = useState("");
  const q = query.trim().toLowerCase();
  const shown = q ? projects.filter((p) => `${p.name} ${p.description ?? ""} ${p.slug}`.toLowerCase().includes(q)) : projects;

  const dialog = dialogOpen && (
    <CreateProjectDialog onClose={() => setDialogOpen(false)} onCreated={() => { setDialogOpen(false); onCreated(); }} />
  );

  if (collapsed) {
    return (
      <aside className="flex h-full w-16 shrink-0 flex-col items-center gap-2 bg-shell-bg-deep py-3" aria-label="Projects">
        <RoundButton icon={PanelLeftOpen} label="Expand projects sidebar" onClick={onToggleCollapse} />
        <ul className="m-0 flex min-h-0 flex-1 list-none flex-col items-center gap-2 overflow-y-auto p-1" aria-label="Projects">
          {projects.map((p) => (
            <li key={p.id}>
              <button
                type="button"
                title={p.name}
                aria-label={p.name}
                aria-pressed={p.id === selectedId}
                onClick={() => onSelect(p.id)}
                className={cn("rounded-[13px] p-0.5", p.id === selectedId && "ring-2 ring-accent", RING)}
              >
                <ProjectMark id={p.id} />
              </button>
            </li>
          ))}
        </ul>
        <RoundButton icon={Plus} label="Create project" onClick={() => setDialogOpen(true)} />
        {dialog}
      </aside>
    );
  }

  return (
    <SideList
      title="Projects"
      actionIcon={Plus}
      actionLabel="Create project"
      onAction={() => setDialogOpen(true)}
      query={query}
      onQueryChange={setQuery}
      searchLabel="Search projects"
      searchPlaceholder="Search"
    >
      <ul className="m-0 flex list-none flex-col gap-0.5 p-0" aria-label="Projects">
        {projects.length === 0 ? (
          <li className="flex flex-col items-start gap-2 px-2.5 py-3">
            {loading ? (
              <p className="m-0 text-sm text-shell-text/70">Loading projects...</p>
            ) : (
              <>
                <p className="m-0 text-sm font-semibold">No projects yet</p>
                <p className="m-0 text-[13px] text-shell-text/70">Organise your work and agent conversations into projects.</p>
                <button type="button" onClick={() => setDialogOpen(true)} className={cn("h-9 rounded-full bg-accent px-4 text-[13px] font-semibold text-on-accent max-md:h-11", RING)}>
                  Create your first project
                </button>
              </>
            )}
          </li>
        ) : shown.length === 0 ? (
          <li className="px-2.5 py-3 text-[13px] text-shell-text/70">No project matches.</li>
        ) : (
          shown.map((p) => (
            <ProjectRow key={p.id} project={p} selected={p.id === selectedId} waiting={waiting[p.id] ?? 0} onSelect={onSelect} onOpenInNewWindow={onOpenInNewWindow} />
          ))
        )}
      </ul>
      {onToggleCollapse && (
        <div className="mt-auto pt-2">
          <RoundButton icon={PanelLeftClose} label="Collapse projects sidebar" onClick={onToggleCollapse} />
        </div>
      )}
      {dialog}
    </SideList>
  );
}
