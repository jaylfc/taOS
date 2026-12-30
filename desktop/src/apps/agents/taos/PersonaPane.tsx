import { PillButton } from "@/components/look";
import { AREA, HEADING } from "../look";
import type { TaosAgentState } from "./use-taos-agent";

export function PersonaPane({ t }: { t: TaosAgentState }) {
  const { config, loadErr, draftPersona, setDraftPersona, personaDirty, setPersonaDirty, personaSaving, personaErr, savePersona } = t;
  return (
          <div className="h-full overflow-auto p-4 flex flex-col gap-3">
            {loadErr ? (
              <div className="text-sm text-shell-danger" role="alert">
                Failed to load: {loadErr}
              </div>
            ) : !config ? (
              <div className="text-sm text-shell-text/70">Loading…</div>
            ) : (
              <>
                <label className="flex flex-col gap-1">
                  <span className={HEADING}>Persona (system-prompt override)</span>
                  <textarea
                    value={draftPersona}
                    onChange={(e) => {
                      setDraftPersona(e.target.value);
                      setPersonaDirty(e.target.value !== (config.persona ?? ""));
                    }}
                    rows={10}
                    aria-label="taOS Agent persona, system-prompt override"
                    placeholder="Leave empty to use the built-in manual as the system prompt."
                    className={`${AREA} resize-none font-mono text-xs`}
                  />
                </label>
                {personaErr && <div className="text-sm text-shell-danger">{personaErr}</div>}
                {personaDirty && (
                  <PillButton
                    variant="primary"
                    className="self-end"
                    onClick={savePersona}
                    disabled={personaSaving}
                    accessibleName="Save taOS Agent persona"
                    aria-busy={personaSaving}
                  >
                    {personaSaving ? "Saving…" : "Save"}
                  </PillButton>
                )}
              </>
            )}
          </div>
  );
}
