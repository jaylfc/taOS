import type { Dispatch, SetStateAction } from "react";
import { AlertCircle, Trash2 } from "lucide-react";
import { Button, Input } from "@/components/ui";
import { LIBRARY_QUALITIES } from "@/lib/library";
import type { LibrarySourceRule } from "@/lib/library";

export interface SourceRuleDraft {
  source_pattern: string;
  quality: string;
  auto_download: boolean;
}

interface Props {
  /** False for members: the rules are listed with no controls. */
  canEdit: boolean;
  rules: LibrarySourceRule[];
  draft: SourceRuleDraft;
  onDraftChange: Dispatch<SetStateAction<SourceRuleDraft>>;
  error: string | null;
  onAdd: () => Promise<void>;
  onDelete: (ruleId: string) => Promise<void>;
}

/** Library settings: the per-source download rules. */
export function SourceRulesSection({ canEdit, rules, draft, onDraftChange, error, onAdd, onDelete }: Props) {
  return (
    <section>
      <p className="text-[10px] uppercase tracking-wider text-shell-text-tertiary mb-2">Per-source Rules</p>
      {error && (
        <div className="flex items-center gap-1.5 text-xs text-red-400 bg-red-500/10 border border-red-500/20 rounded-md px-2 py-1 mb-2">
          <AlertCircle size={12} aria-hidden="true" />
          {error}
        </div>
      )}
      {rules.length > 0 ? (
        <table className="w-full text-xs">
          <thead>
            <tr className="text-shell-text-tertiary border-b border-white/5">
              <th className="text-left pb-1.5 font-normal" scope="col">Source pattern</th>
              <th className="text-left pb-1.5 font-normal" scope="col">Quality</th>
              <th className="text-left pb-1.5 font-normal" scope="col">Auto-download</th>
              <th className="pb-1.5 w-8"></th>
            </tr>
          </thead>
          <tbody>
            {rules.map((rule) => (
              <tr key={rule.id} className="border-t border-white/5">
                <td className="py-1.5 pr-2 text-shell-text-secondary">{rule.source_pattern}</td>
                <td className="py-1.5 pr-2 text-shell-text-secondary">{rule.quality}</td>
                <td className="py-1.5 pr-2 text-shell-text-secondary">{rule.auto_download ? "Yes" : "No"}</td>
                <td className="py-1.5">
                  {canEdit && <Button
                    variant="ghost"
                    size="icon"
                    className="h-6 w-6 hover:text-red-400 hover:bg-red-500/15"
                    onClick={() => void onDelete(rule.id)}
                    aria-label={`Delete rule for ${rule.source_pattern}`}
                  >
                    <Trash2 size={11} />
                  </Button>}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      ) : (
        <p className="text-xs text-shell-text-tertiary italic">No source rules yet</p>
      )}

      {/* Add rule form */}
      {canEdit && <div className="border-t border-white/5 pt-3 mt-3 space-y-2">
        <p className="text-[10px] text-shell-text-tertiary uppercase tracking-wider">Add rule</p>
        <div className="grid grid-cols-3 gap-2">
          <div className="space-y-1">
            <label className="text-[10px] text-shell-text-tertiary" htmlFor="rule-source">Source pattern</label>
            <Input
              id="rule-source"
              type="text"
              placeholder="*youtube.com/*"
              value={draft.source_pattern}
              onChange={(e) => onDraftChange((prev) => ({ ...prev, source_pattern: e.target.value }))}
              className="h-7 text-xs"
            />
          </div>
          <div className="space-y-1">
            <label className="text-[10px] text-shell-text-tertiary" htmlFor="rule-quality">Quality</label>
            <select
              id="rule-quality"
              value={draft.quality}
              onChange={(e) => onDraftChange((prev) => ({ ...prev, quality: e.target.value }))}
              className="flex h-7 w-full rounded-lg border border-white/10 bg-shell-bg-deep px-2 text-xs text-shell-text focus-visible:outline-none focus-visible:border-accent/40"
            >
              {LIBRARY_QUALITIES.map((q) => (
                <option key={q} value={q}>{q === "best" ? "Best" : `${q}p`}</option>
              ))}
            </select>
          </div>
          <div className="space-y-1">
            <label className="text-[10px] text-shell-text-tertiary" htmlFor="rule-auto-download">Auto-download</label>
            <input
              id="rule-auto-download"
              type="checkbox"
              checked={draft.auto_download}
              onChange={(e) => onDraftChange((prev) => ({ ...prev, auto_download: e.target.checked }))}
              className="h-4 w-4 block mt-1.5"
            />
          </div>
        </div>
        <Button
          size="sm"
          className="text-xs"
          onClick={() => void onAdd()}
          disabled={!draft.source_pattern.trim()}
          aria-label="Add source rule"
        >
          Add rule
        </Button>
      </div>}
    </section>
  );
}
