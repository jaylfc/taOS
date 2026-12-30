import { PillButton } from "@/components/look";
import { QUIET_TEXT } from "@/apps/agents/look";
import type { PersonaSelection } from "./types";

export function PersonaBlank({ onSelect }: { onSelect: (s: PersonaSelection) => void }) {
  return (
    <div className="flex flex-col items-center justify-center min-h-[320px] gap-3 text-center">
      <p className={`max-w-sm text-sm ${QUIET_TEXT}`}>
        Deploy with no persona. You can add one later from the Agent Settings &rarr; Persona tab.
      </p>
      <PillButton variant="primary" onClick={() => onSelect({ kind: "blank", soul_md: "", agent_md: "" })}>
        Deploy with no persona
      </PillButton>
    </div>
  );
}
