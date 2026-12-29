import { COLUMN } from "./look";
import { SECTION_TITLE, type Section } from "./AgentSide";
import { ArchivedAgentsPanel } from "./ArchivedAgents";
import { RegistryPanel } from "./RegistryPanel";
import { BaseImagesPanel } from "./BaseImagesPanel";
import { RequestsPanel } from "./RequestsPanel";
import { type ArchivedAgent } from "./types";

/** The pages that are not one agent: requests, registry, archive, base images. */
export function SectionPage({
  section,
  archived,
  onRestore,
  onPurge,
}: {
  section: Section;
  archived: ArchivedAgent[];
  onRestore: (id: string, name: string) => void;
  onPurge: (id: string, name: string) => void;
}) {
  return (
    <div className="h-full overflow-auto px-6 py-5 max-md:px-4">
      <div className={`${COLUMN} flex flex-col gap-4`}>
        <h2 className="m-0 text-2xl font-bold max-md:text-[22px]">{SECTION_TITLE[section]}</h2>
        {section === "requests" && <RequestsPanel />}
        {section === "registry" && <RegistryPanel page />}
        {section === "archived" && <ArchivedAgentsPanel page archived={archived} onRestore={onRestore} onPurge={onPurge} />}
        {section === "images" && <BaseImagesPanel page />}
      </div>
    </div>
  );
}
