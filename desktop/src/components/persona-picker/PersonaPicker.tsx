import { useState } from "react";
import { PillTabs } from "@/components/look";
import type { PersonaSelection } from "./types";
import { PersonaBrowse } from "./PersonaBrowse";
import { PersonaCreate } from "./PersonaCreate";
import { PersonaBlank } from "./PersonaBlank";

type Tab = "browse" | "create" | "blank";

const TABS = [
  { id: "browse", label: "Browse" },
  { id: "create", label: "Create new" },
  { id: "blank", label: "Blank" },
];

export function PersonaPicker({
  onSelect,
}: {
  onSelect: (s: PersonaSelection) => void;
}) {
  const [tab, setTab] = useState<Tab>("browse");

  return (
    <div className="flex flex-col gap-3">
      <PillTabs label="Persona source" tabs={TABS} active={tab} onSelect={(id) => setTab(id as Tab)} />
      {tab === "browse" && <PersonaBrowse onSelect={onSelect} />}
      {tab === "create" && <PersonaCreate onSelect={onSelect} />}
      {tab === "blank" && <PersonaBlank onSelect={onSelect} />}
    </div>
  );
}
