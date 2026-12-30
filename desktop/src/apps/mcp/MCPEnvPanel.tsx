import { useCallback, useEffect, useRef, useState } from "react";
import { Eye, EyeOff, X } from "lucide-react";
import { PillButton, RoundButton } from "@/components/look";
import { cn } from "@/lib/utils";
import { getEnvNames, saveEnv, words } from "./api";
import { LoadProblem } from "./LoadProblem";

interface Row {
  id: number;
  name: string;
  value: string;
  shown: boolean;
  /** Kept by the controller already; its value never comes back. */
  saved: boolean;
}

const FIELD = "h-9 min-w-0 rounded-xl bg-shell-surface-active px-3 font-mono text-[13px] text-shell-text outline-none placeholder:text-shell-text/60 focus-visible:ring-2 focus-visible:ring-accent max-md:h-11 max-md:text-base";

export function MCPEnvPanel({ serverId }: { serverId: string }) {
  const [rows, setRows] = useState<Row[] | null>(null);
  const [problem, setProblem] = useState<string | null>(null);
  const [saving, setSaving] = useState(false);
  const [note, setNote] = useState<{ words: string; bad: boolean } | null>(null);
  const next = useRef(0);

  const load = useCallback(async () => {
    setProblem(null);
    try {
      const names = await getEnvNames(serverId);
      setRows(names.map((name) => ({ id: next.current++, name, value: "", shown: false, saved: true })));
    } catch (e) {
      setProblem(words(e));
    }
  }, [serverId]);
  useEffect(() => { void load(); }, [load]);

  if (problem) return <LoadProblem words={problem} onRetry={() => void load()} />;
  if (!rows) return <p className="m-0 text-sm text-shell-text/70">Loading...</p>;

  const change = (id: number, part: Partial<Row>) => {
    setNote(null);
    setRows((all) => all && all.map((r) => (r.id === id ? { ...r, ...part } : r)));
  };
  const typed = rows.filter((r) => r.value !== "" || (!r.saved && r.name.trim() !== ""));

  async function save() {
    const bad = typed.find((r) => !/^[A-Za-z_][A-Za-z0-9_]*$/.test(r.name.trim()));
    if (bad) return setNote({ words: "A name has letters, digits and _ only, and starts with no digit.", bad: true });
    const names = typed.map((r) => r.name.trim());
    if (new Set(names).size < names.length) return setNote({ words: "Two entries have the same name.", bad: true });
    if (typed.some((r) => r.value === "")) return setNote({ words: "Type a value for each new name.", bad: true });
    setSaving(true);
    try {
      await saveEnv(serverId, Object.fromEntries(typed.map((r) => [r.name.trim(), r.value])));
      await load();
      setNote({ words: "Saved. The server uses it from its next start.", bad: false });
    } catch (e) {
      setNote({ words: words(e), bad: true });
    }
    setSaving(false);
  }

  return (
    <div className="mx-auto flex w-full max-w-[720px] flex-col gap-3">
      <p className="m-0 text-sm text-shell-text/70">
        Keys and settings the server gets when it starts. They are kept as secrets: a saved value is never shown again, only replaced.
      </p>
      {rows.length === 0 && <p className="m-0 rounded-[20px] bg-shell-surface p-4 text-sm font-semibold">Nothing set yet</p>}
      {rows.map((r) => {
        const called = r.name || "new variable";
        return (
          <div key={r.id} className="flex flex-wrap items-center gap-2">
            <input value={r.name} readOnly={r.saved} disabled={saving} onChange={(e) => change(r.id, { name: e.target.value })} placeholder="NAME"
              aria-label={r.saved ? `Name of ${called}` : "Name of the new variable"} autoCapitalize="none" spellCheck={false}
              className={cn(FIELD, "w-[13rem] max-md:w-full", r.saved && "bg-transparent px-1 font-semibold")} />
            <input value={r.value} type={r.shown ? "text" : "password"} autoComplete="off" disabled={saving} onChange={(e) => change(r.id, { value: e.target.value })}
              placeholder={r.saved ? "Saved. Type to replace it" : "Value"} aria-label={`Value of ${called}`} className={cn(FIELD, "flex-1")} />
            <RoundButton icon={r.shown ? EyeOff : Eye} label={r.shown ? `Hide value of ${called}` : `Show value of ${called}`}
              disabled={saving || r.value === ""} onClick={() => change(r.id, { shown: !r.shown })} />
            {!r.saved && <RoundButton icon={X} label={`Discard ${called}`} disabled={saving} onClick={() => setRows((all) => all && all.filter((x) => x.id !== r.id))} />}
          </div>
        );
      })}
      <div className="flex flex-wrap items-center gap-3 pt-1">
        <PillButton onClick={() => { setNote(null); setRows([...rows, { id: next.current++, name: "", value: "", shown: false, saved: false }]); }} disabled={saving}>Add variable</PillButton>
        <PillButton variant="primary" onClick={() => void save()} disabled={saving || typed.length === 0} accessibleName="Save environment values">
          {saving ? "Saving..." : "Save"}
        </PillButton>
        {note && <p role={note.bad ? "alert" : "status"} className={cn("m-0 text-sm", note.bad ? "text-shell-danger" : "text-shell-text/70")}>{note.words}</p>}
      </div>
    </div>
  );
}
