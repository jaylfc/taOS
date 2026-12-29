import { Check } from "lucide-react";
import { Avatar, PillButton } from "@/components/look";
import { CARD, DANGER_TEXT, QUIET_TEXT } from "@/apps/agents/look";
import type { PersonaSummary } from "./types";

export type PersonaDetail = { soul_md: string; agent_md?: string; name: string; source: string; id: string };

/** One persona's words, and the button that takes it. */
export function PersonaPreview({
  persona,
  source,
  detail,
  loading,
  error,
  onUse,
}: {
  persona: PersonaSummary;
  source: string;
  detail: PersonaDetail | null;
  loading: boolean;
  error: string | null;
  onUse: () => void;
}) {
  return (
    <>
      <div className="flex shrink-0 items-center gap-3">
        <Avatar id={`${persona.source}:${persona.id}`} name={persona.name} size={38} />
        <div className="min-w-0">
          <h3 className="m-0 truncate text-[15px] font-semibold">{persona.name}</h3>
          <span className={`text-xs ${QUIET_TEXT}`}>{source}</span>
        </div>
      </div>
      {error && <p role="alert" className={`m-0 text-sm ${DANGER_TEXT}`}>{error}</p>}
      {loading && <p className={`m-0 text-sm ${QUIET_TEXT}`}>Loading...</p>}
      {detail && (
        <>
          <pre
            tabIndex={0}
            className={`${CARD} m-0 min-h-0 flex-1 overflow-y-auto whitespace-pre-wrap p-3 font-mono text-xs leading-relaxed outline-none focus-visible:ring-2 focus-visible:ring-inset focus-visible:ring-accent`}
          >
            {detail.soul_md || "(no persona content)"}
          </pre>
          <PillButton variant="primary" icon={Check} className="self-start" onClick={onUse}>
            Use this persona
          </PillButton>
        </>
      )}
    </>
  );
}
