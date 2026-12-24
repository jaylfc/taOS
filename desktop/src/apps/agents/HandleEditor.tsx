import { useEffect, useState } from "react";
import { CheckCircle, XCircle, Pencil } from "lucide-react";
import { Button, Input } from "@/components/ui";

export interface FormerHandle {
  handle: string;
  since: number;
  until: number;
}

const bare = (s: string) => (s.startsWith("@") ? s.slice(1) : s);

/** An agent's handle: shown, edited, and the handles it was "formerly". */
export function HandleEditor({
  canonicalId,
  handle,
  formerHandles = [],
  canEdit,
  onPatchHandle,
  onChanged,
}: {
  canonicalId: string;
  handle: string;
  formerHandles?: FormerHandle[];
  canEdit: boolean;
  onPatchHandle: (id: string, handle: string) => Promise<void>;
  onChanged: () => void;
}) {
  const [editing, setEditing] = useState(false);
  const [draft, setDraft] = useState(bare(handle));
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    setDraft(bare(handle));
  }, [handle]);

  function cancel() {
    setDraft(bare(handle));
    setEditing(false);
    setError(null);
  }

  async function run(work: () => Promise<void>) {
    setSaving(true);
    setError(null);
    try {
      await work();
    } catch (e: unknown) {
      setError(e instanceof Error ? e.message : String(e));
    } finally {
      setSaving(false);
    }
  }

  function save() {
    const next = bare(draft.trim());
    if (next === bare(handle)) return cancel();
    void run(async () => {
      await onPatchHandle(canonicalId, next);
      setEditing(false);
    });
  }

  function release(old: string) {
    void run(async () => {
      const resp = await fetch(
        `/api/agents/registry/${encodeURIComponent(canonicalId)}/former-handles/${encodeURIComponent(old)}`,
        { method: "DELETE", credentials: "include" },
      );
      if (!resp.ok) {
        const body = (await resp.json().catch(() => ({}))) as { error?: string };
        throw new Error(body.error ?? `HTTP ${resp.status}`);
      }
      onChanged();
    });
  }

  return (
    <div className="flex items-center gap-2 mt-1 flex-wrap">
      <span className="text-[11px] text-shell-text-tertiary">
        {handle ? `@${bare(handle)}` : "no handle"}
      </span>
      {canEdit &&
        (editing ? (
          <>
            <Input
              value={draft}
              aria-label="Agent handle"
              onChange={(e) => setDraft(e.target.value)}
              className="h-7 text-xs w-40"
              autoFocus
              onKeyDown={(e) => {
                if (e.key === "Enter") save();
                if (e.key === "Escape") cancel();
              }}
              disabled={saving}
            />
            <Button
              variant="ghost"
              size="icon"
              className="h-7 w-7 hover:bg-emerald-500/15 hover:text-emerald-400"
              onClick={save}
              disabled={saving}
              title="Save handle"
            >
              <CheckCircle size={14} />
            </Button>
            <Button
              variant="ghost"
              size="icon"
              className="h-7 w-7 hover:bg-zinc-500/15 hover:text-zinc-400"
              onClick={cancel}
              disabled={saving}
              title="Cancel"
            >
              <XCircle size={14} />
            </Button>
          </>
        ) : (
          <Button
            variant="ghost"
            size="icon"
            className="h-7 w-7 hover:bg-white/[0.06] hover:text-shell-text"
            onClick={() => setEditing(true)}
            title="Edit handle"
          >
            <Pencil size={12} />
          </Button>
        ))}
      {formerHandles.map((f) => (
        <span key={f.handle} className="inline-flex items-center gap-1 text-[11px] text-shell-text-tertiary">
          formerly @{bare(f.handle)}
          {canEdit && (
            <button
              type="button"
              className="underline hover:text-shell-text disabled:opacity-50"
              onClick={() => release(f.handle)}
              disabled={saving}
              aria-label={`Release former handle ${bare(f.handle)}`}
              title={`Held until ${new Date(f.until * 1000).toLocaleDateString()}. Releasing lets another agent take it.`}
            >
              release
            </button>
          )}
        </span>
      ))}
      {error && (
        <span className="text-[11px] text-red-400" role="alert">{error}</span>
      )}
    </div>
  );
}
