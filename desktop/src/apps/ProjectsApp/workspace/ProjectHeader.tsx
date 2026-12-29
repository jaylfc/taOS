import { Plus } from "lucide-react";
import type { Project, ProjectMember } from "@/lib/projects";
import { Avatar, PillButton } from "@/components/look";
import { ProjectMark } from "../shell/ProjectMark";

/** "Alex, Sam and 2 agents": the people by name, the agents as a number. */
export function peopleLine(people: string[], agents: number): string {
  const parts = agents > 0 ? [...people, `${agents} ${agents === 1 ? "agent" : "agents"}`] : people;
  if (parts.length === 0) return "";
  if (parts.length === 1) return parts[0]!;
  return `${parts.slice(0, -1).join(", ")} and ${parts[parts.length - 1]}`;
}

export const isAgentMember = (m: ProjectMember) => m.member_kind === "native" || m.member_kind === "clone";

export function ProjectHeader({ project, members, userId, userName, nameOf, compact, onInvite, onNewCard }: {
  project: Project;
  members: ProjectMember[] | null;
  userId: string | null;
  userName: string;
  nameOf: (id: string) => string;
  compact?: boolean;
  onInvite: () => void;
  /** Left out where the round button already offers it. */
  onNewCard?: () => void;
}) {
  const others = (members ?? []).filter((m) => m.member_id !== userId);
  const humans = others.filter((m) => !isAgentMember(m));
  const agents = others.filter(isAgentMember);
  const people = [userName, ...humans.map((m) => nameOf(m.member_id))].filter(Boolean);
  const faces = [
    ...(userId ? [{ id: userId, person: true }] : []),
    ...humans.map((m) => ({ id: m.member_id, person: true })),
    ...agents.map((m) => ({ id: m.member_id, person: false })),
  ].slice(0, 4);
  return (
    <header className="flex flex-wrap items-center gap-x-4 gap-y-3">
      <ProjectMark id={project.id} size={56} />
      <div className="min-w-0 flex-1 basis-40">
        <h1 title={project.name} className="m-0 truncate text-2xl font-bold leading-8 tracking-tight">{project.name}</h1>
        <p className="m-0 truncate text-sm text-shell-text/70">
          {members === null ? "Members unknown" : peopleLine(people, agents.length)}
        </p>
        {project.description && <p className="m-0 truncate text-[13px] text-shell-text/70" title={project.description}>{project.description}</p>}
      </div>
      {!compact && faces.length > 0 && (
        <div aria-hidden="true" className="flex -space-x-2">
          {faces.map((f) => <Avatar key={f.id} id={f.id} person={f.person} size={32} className="ring-2 ring-shell-bg" />)}
        </div>
      )}
      <div className={`flex gap-2.5 ${compact ? "w-full" : ""}`}>
        <PillButton icon={Plus} onClick={onInvite}>Invite</PillButton>
        {onNewCard && <PillButton icon={Plus} variant="primary" onClick={onNewCard}>New card</PillButton>}
      </div>
    </header>
  );
}
