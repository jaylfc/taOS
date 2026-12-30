import { Plus, X } from "lucide-react";
import { PillButton } from "@/components/look";
import { DANGER_TEXT, HEADING, QUIET_TEXT } from "@/apps/agents/look";

/** The models an agent may use, as chips, with the current one kept. */
export function PermittedModels({
  models,
  current,
  badge,
  addLabel,
  removeLabel,
  saveLabel,
  dirty,
  saving,
  error,
  onAdd,
  onRemove,
  onSave,
}: {
  models: string[];
  current: string;
  badge?: (model: string) => React.ReactNode;
  addLabel: string;
  removeLabel: (model: string) => string;
  saveLabel: string;
  dirty: boolean;
  saving: boolean;
  error: string | null;
  onAdd: () => void;
  onRemove: (model: string) => void;
  onSave: () => void;
}) {
  return (
    <section aria-label="Permitted models" className="flex flex-col items-start gap-2">
      <div className="flex items-center gap-3">
        <h3 className={HEADING}>Permitted models</h3>
        <PillButton icon={Plus} accessibleName={addLabel} onClick={onAdd}>Add</PillButton>
      </div>

      {models.length === 0 ? (
        <p className={`m-0 text-sm ${QUIET_TEXT}`}>No models in the permitted set yet.</p>
      ) : (
        <ul className="m-0 flex list-none flex-wrap gap-2 p-0" aria-label="Permitted model chips">
          {models.map((m) => {
            const isCurrent = m === current;
            return (
              <li key={m} className="flex min-h-9 items-center gap-2 rounded-full bg-shell-surface-active py-0.5 pl-3 pr-0.5 text-xs">
                <code>{m}</code>
                {badge?.(m)}
                {isCurrent && (
                  <span className="rounded-full bg-accent px-2 py-0.5 text-xs leading-none text-on-accent" aria-label="current primary model">
                    current
                  </span>
                )}
                <button
                  type="button"
                  onClick={() => onRemove(m)}
                  disabled={isCurrent}
                  aria-label={isCurrent ? `Cannot remove current model ${m}` : removeLabel(m)}
                  className="flex size-8 shrink-0 items-center justify-center rounded-full outline-none hover:bg-shell-border-strong focus-visible:ring-2 focus-visible:ring-accent disabled:opacity-20 max-md:size-11"
                >
                  <X size={14} aria-hidden="true" />
                </button>
              </li>
            );
          })}
        </ul>
      )}

      {error && <div className={`text-sm ${DANGER_TEXT}`}>{error}</div>}

      {dirty && (
        <PillButton variant="primary" onClick={onSave} disabled={saving} aria-busy={saving} accessibleName={saveLabel}>
          {saving ? "Saving…" : "Save"}
        </PillButton>
      )}
    </section>
  );
}
