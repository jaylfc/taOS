import { type ReactNode } from "react";
import { Archive, Inbox, Layers, Plus, ShieldCheck, Upload } from "lucide-react";
import { SideItem, SideList } from "@/components/look";

export type Section = "requests" | "registry" | "archived" | "images";

export const SECTION_TITLE: Record<Section, string> = {
  requests: "Requests",
  registry: "Registry",
  archived: "Archived",
  images: "Base images",
};

/** The side column: title, deploy, search, the agents, then the other pages. */
export function AgentSide({
  query,
  onQuery,
  onDeploy,
  onImport,
  section,
  onSection,
  showRequests,
  requestCount,
  archivedCount,
  children,
}: {
  query: string;
  onQuery: (q: string) => void;
  onDeploy: () => void;
  onImport: () => void;
  section: Section | null;
  onSection: (s: Section) => void;
  showRequests: boolean;
  requestCount: number;
  archivedCount: number;
  children: ReactNode;
}) {
  const item = (id: Section, icon: typeof Inbox, count?: number) => (
    <SideItem icon={icon} label={SECTION_TITLE[id]} count={count} selected={section === id} onClick={() => onSection(id)} />
  );
  return (
    <SideList title="Agents" actionIcon={Plus} actionLabel="Deploy new agent" onAction={onDeploy} query={query} onQueryChange={onQuery}>
      {children}
      <nav aria-label="Agent pages" className="mt-auto flex shrink-0 flex-col gap-0.5 pt-4">
        {showRequests && item("requests", Inbox, requestCount)}
        {item("registry", ShieldCheck)}
        {archivedCount > 0 && item("archived", Archive, archivedCount)}
        {item("images", Layers)}
        <SideItem icon={Upload} label="Import an existing agent" onClick={onImport} />
      </nav>
    </SideList>
  );
}
