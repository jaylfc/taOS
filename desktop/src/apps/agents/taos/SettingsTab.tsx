import { PillButton } from "@/components/look";
import { PermittedModels } from "@/components/agent-settings/PermittedModels";
import { DANGER_TEXT, HEADING, QUIET_TEXT } from "../look";
import type { TaosAgentState } from "./use-taos-agent";

export function SettingsTab({ t }: { t: TaosAgentState }) {
  const {
    config, loadErr, modelErr, draftPermitted, draftDirty, permittedSaving, permittedErr, currentModel,
    savedModelBadge, setPickerOpen, setAddPickerOpen, ensureModelsLoaded, removeFromPermitted, savePermitted,
  } = t;
  return (
          <div className="h-full overflow-auto p-4 flex flex-col gap-4">
            {loadErr ? (
              <div className={`text-sm ${DANGER_TEXT}`} role="alert">
                Failed to load taOS Agent config: {loadErr}
              </div>
            ) : !config ? (
              <div className={`text-sm ${QUIET_TEXT}`}>Loading…</div>
            ) : (
              <>
                <div className="text-sm">
                  This is the taOS system agent. It runs <b>opencode</b> and is always present.
                </div>

                <div className="flex flex-wrap items-center gap-3">
                  <h3 className={HEADING}>Model</h3>
                  <code className="text-sm [overflow-wrap:anywhere]">{currentModel || "(not set)"}</code>
                  {savedModelBadge(currentModel)}
                  <PillButton
                    onClick={async () => { setPickerOpen(true); await ensureModelsLoaded(); }}
                    accessibleName="Change taOS Agent model"
                  >
                    Change model
                  </PillButton>
                </div>
                {modelErr && <div className={`text-sm ${DANGER_TEXT}`}>{modelErr}</div>}

                <PermittedModels
                  models={draftPermitted}
                  current={currentModel ?? ""}
                  badge={savedModelBadge}
                  addLabel="Add permitted model for taOS Agent"
                  removeLabel={(m) => `Remove ${m} from taOS Agent permitted models`}
                  saveLabel="Save taOS Agent permitted models"
                  dirty={draftDirty}
                  saving={permittedSaving}
                  error={permittedErr}
                  onAdd={async () => { setAddPickerOpen(true); await ensureModelsLoaded(); }}
                  onRemove={removeFromPermitted}
                  onSave={savePermitted}
                />

                {config.key_masked && (
                  <div className="flex items-center gap-2">
                    <h3 className={HEADING}>API key</h3>
                    <code className="rounded-full bg-shell-surface-active px-3 py-1 text-xs" aria-label="Masked API key">
                      {config.key_masked}
                    </code>
                  </div>
                )}
              </>
            )}
          </div>
  );
}
