import type { TaosAgentState } from "./use-taos-agent";

export function SettingsTab({ t }: { t: TaosAgentState }) {
  const {
    config, loadErr, modelErr, draftPermitted, draftDirty, permittedSaving, permittedErr, currentModel,
    savedModelBadge, setPickerOpen, setAddPickerOpen, ensureModelsLoaded, removeFromPermitted, savePermitted,
  } = t;
  return (
          <div className="h-full overflow-auto p-4 flex flex-col gap-4">
            {loadErr ? (
              <div className="text-xs text-[var(--color-shell-hue-red)]" role="alert">
                Failed to load taOS Agent config: {loadErr}
              </div>
            ) : !config ? (
              <div className="text-sm opacity-60">Loading…</div>
            ) : (
              <>
                <div className="text-sm">
                  This is the taOS system agent. It runs <b>opencode</b> and is always present.
                </div>

                {/* Model */}
                <div className="flex items-center gap-2 flex-wrap">
                  <span className="opacity-60 text-sm">Model</span>
                  <code className="text-sm">{currentModel || "(not set)"}</code>
                  {savedModelBadge(currentModel)}
                  <button
                    onClick={async () => { setPickerOpen(true); await ensureModelsLoaded(); }}
                    aria-label="Change taOS Agent model"
                    className="bg-shell-surface-active hover:bg-shell-surface-active px-2.5 py-1 rounded text-xs"
                  >
                    Change model
                  </button>
                </div>
                {modelErr && <div className="text-xs text-[var(--color-shell-hue-red)]">{modelErr}</div>}

                {/* Permitted models */}
                <section aria-label="Permitted models">
                  <div className="flex items-center gap-2 mb-2">
                    <span className="opacity-60 text-sm">Permitted models</span>
                    <button
                      onClick={async () => { setAddPickerOpen(true); await ensureModelsLoaded(); }}
                      aria-label="Add permitted model for taOS Agent"
                      className="bg-shell-surface-active hover:bg-shell-surface-active px-2.5 py-1 rounded text-xs"
                    >
                      + Add
                    </button>
                  </div>

                  {draftPermitted.length === 0 ? (
                    <p className="text-xs opacity-50">No models in the permitted set yet.</p>
                  ) : (
                    <ul className="flex flex-wrap gap-2" aria-label="Permitted model chips">
                      {draftPermitted.map((m) => {
                        const isCurrent = m === currentModel;
                        return (
                          <li
                            key={m}
                            className="flex items-center gap-1.5 bg-shell-surface-active rounded px-2 py-0.5 text-xs"
                          >
                            <code>{m}</code>
                            {savedModelBadge(m)}
                            {isCurrent && (
                              <span
                                className="bg-accent/50 text-blue-200 px-1.5 py-0.5 rounded text-[10px] leading-none"
                                aria-label="current primary model"
                              >
                                current
                              </span>
                            )}
                            <button
                              onClick={() => removeFromPermitted(m)}
                              disabled={isCurrent}
                              aria-label={
                                isCurrent
                                  ? `Cannot remove current model ${m}`
                                  : `Remove ${m} from taOS Agent permitted models`
                              }
                              className="opacity-60 hover:opacity-100 disabled:opacity-20 disabled:cursor-not-allowed leading-none"
                            >
                              ×
                            </button>
                          </li>
                        );
                      })}
                    </ul>
                  )}

                  {permittedErr && <div className="text-xs text-[var(--color-shell-hue-red)] mt-2">{permittedErr}</div>}

                  {draftDirty && (
                    <button
                      onClick={savePermitted}
                      disabled={permittedSaving}
                      aria-label="Save taOS Agent permitted models"
                      aria-busy={permittedSaving}
                      className="mt-2 bg-accent text-on-accent hover:bg-accent/90 disabled:opacity-50 px-3 py-1.5 rounded text-xs"
                    >
                      {permittedSaving ? "Saving…" : "Save"}
                    </button>
                  )}
                </section>

                {config.key_masked && (
                  <div className="flex items-center gap-2">
                    <span className="opacity-60 text-xs">API key</span>
                    <code className="text-xs bg-shell-surface-active px-2 py-0.5 rounded" aria-label="Masked API key">
                      {config.key_masked}
                    </code>
                  </div>
                )}
              </>
            )}
          </div>
  );
}
