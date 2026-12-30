import { PillButton } from "@/components/look";

export function MigrationBanner({ agent, onDismiss, onAddPersona }: {
  agent: { migrated_to_v2_personas?: boolean };
  onDismiss: () => void;
  onAddPersona: () => void;
}) {
  if (agent?.migrated_to_v2_personas) return null;
  return (
    <div className="flex shrink-0 flex-wrap items-center justify-between gap-3 rounded-[20px] bg-shell-surface px-4 py-3">
      <span className="min-w-0 flex-[1_1_16rem] text-sm">
        Memory upgraded. This agent now knows how to use taOSmd. Add a persona to give it character.
      </span>
      <div className="flex flex-wrap gap-2">
        <PillButton onClick={onAddPersona}>Add persona</PillButton>
        <PillButton onClick={onDismiss}>Dismiss</PillButton>
      </div>
    </div>
  );
}
