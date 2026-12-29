import type { TaosAgentState } from "./use-taos-agent";

export function PersonaPane({ t }: { t: TaosAgentState }) {
  const { config, loadErr, draftPersona, setDraftPersona, personaDirty, setPersonaDirty, personaSaving, personaErr, savePersona } = t;
  return (
          <div className="h-full overflow-auto p-4 flex flex-col gap-3">
            {loadErr ? (
              <div className="text-xs text-[var(--color-shell-hue-red)]" role="alert">
                Failed to load: {loadErr}
              </div>
            ) : !config ? (
              <div className="text-sm opacity-60">Loading…</div>
            ) : (
              <>
                <label className="flex flex-col gap-1">
                  <span className="text-xs uppercase opacity-60">Persona (system-prompt override)</span>
                  <textarea
                    value={draftPersona}
                    onChange={(e) => {
                      setDraftPersona(e.target.value);
                      setPersonaDirty(e.target.value !== (config.persona ?? ""));
                    }}
                    rows={10}
                    aria-label="taOS Agent persona — system-prompt override"
                    placeholder="Leave empty to use the built-in manual as the system prompt."
                    className="border border-shell-border rounded bg-shell-bg px-2 py-1 font-mono text-xs text-shell-text-secondary resize-none focus:outline-none focus:ring-1 focus:ring-accent"
                  />
                </label>
                {personaErr && <div className="text-xs text-[var(--color-shell-hue-red)]">{personaErr}</div>}
                {personaDirty && (
                  <button
                    onClick={savePersona}
                    disabled={personaSaving}
                    aria-label="Save taOS Agent persona"
                    aria-busy={personaSaving}
                    className="self-end bg-accent text-on-accent hover:bg-accent/90 disabled:opacity-50 px-3 py-1.5 rounded text-sm transition-colors"
                  >
                    {personaSaving ? "Saving…" : "Save"}
                  </button>
                )}
              </>
            )}
          </div>
  );
}
