import { useCallback, useEffect, useState } from "react";
import { PillButton } from "@/components/look";
import { cn } from "@/lib/utils";
import { getConfig, saveConfig, words } from "./api";
import { LoadProblem } from "./LoadProblem";

function read(text: string): object | null {
  try {
    const v: unknown = JSON.parse(text);
    return v && typeof v === "object" && !Array.isArray(v) ? v : null;
  } catch {
    return null;
  }
}

export function MCPConfigPanel({ serverId }: { serverId: string }) {
  const [text, setText] = useState<string | null>(null);
  const [problem, setProblem] = useState<string | null>(null);
  const [saving, setSaving] = useState(false);
  const [note, setNote] = useState<{ words: string; bad: boolean } | null>(null);
  const [savedText, setSavedText] = useState<string | null>(null);

  const load = useCallback(() => {
    setProblem(null);
    getConfig(serverId).then((c) => {
      const t = JSON.stringify(c, null, 2);
      setText(t);
      setSavedText(t);
    }, (e) => setProblem(words(e)));
  }, [serverId]);
  useEffect(load, [load]);

  // without the stored configuration there is nothing to edit: saving would wipe it
  if (problem) return <LoadProblem words={problem} onRetry={load} />;
  if (text === null) return <p className="m-0 text-sm text-shell-text/70">Loading...</p>;

  const config = read(text);
  async function save() {
    if (!config) return;
    const sent = text;
    setSaving(true);
    setNote(null);
    try {
      await saveConfig(serverId, config);
      setSavedText(sent);
      setNote({ words: "Saved. The server uses it from its next start.", bad: false });
    } catch (e) {
      setNote({ words: words(e), bad: true });
    }
    setSaving(false);
  }

  return (
    <div className="mx-auto flex w-full max-w-[720px] flex-col gap-3">
      <p className="m-0 text-sm text-shell-text/70">
        The server&apos;s configuration as JSON. Values under &quot;env&quot; are shown as [redacted]; left like that, they stay as they are.
      </p>
      <textarea
        value={text}
        onChange={(e) => { setText(e.target.value); setNote(null); }}
        rows={14}
        spellCheck={false}
        aria-label="Server configuration JSON"
        aria-invalid={!config}
        className={cn(
          "w-full resize-y rounded-xl bg-shell-surface-active px-3 py-2 font-mono text-[13px] text-shell-text outline-none focus-visible:ring-2 focus-visible:ring-accent max-md:text-base",
          !config && "ring-2 ring-shell-danger/60",
        )}
      />
      <div className="flex flex-wrap items-center gap-3">
        <PillButton variant="primary" onClick={() => void save()} disabled={saving || !config} accessibleName="Save configuration">
          {saving ? "Saving..." : "Save"}
        </PillButton>
        {!config && <p role="alert" className="m-0 text-sm text-shell-danger">This is not a JSON object.</p>}
        {config && note && !note.bad && text === savedText && <p role="status" className="m-0 text-sm text-shell-text/70">{note.words}</p>}
        {config && note && note.bad && <p role="alert" className="m-0 text-sm text-shell-danger">{note.words}</p>}
      </div>
    </div>
  );
}
