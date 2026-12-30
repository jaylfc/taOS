import { useEffect, useState } from "react";
import { X } from "lucide-react";
import { PillButton, RoundButton } from "@/components/look";
import { getVersions, getVersionText, words } from "./api";
import { when, type Version } from "./types";

/** The earlier versions of one entry, newest first. */
export function EntryHistory({ docId, entryId, onClose }: { docId: string; entryId: string; onClose: () => void }) {
  const [versions, setVersions] = useState<Version[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [tries, setTries] = useState(0);
  const [open, setOpen] = useState<{ index: number; text: string | null } | null>(null);

  useEffect(() => {
    let gone = false;
    setError(null);
    getVersions(docId, entryId).then(
      (v) => { if (!gone) setVersions([...v].reverse()); },
      (e) => { if (!gone) setError(words(e)); },
    );
    return () => { gone = true; };
  }, [docId, entryId, tries]);

  const reading = open && open.text === null ? open.index : null;
  useEffect(() => {
    if (reading === null) return;
    let gone = false;
    setError(null);
    getVersionText(docId, entryId, reading).then(
      (text) => { if (!gone) setOpen({ index: reading, text }); },
      (e) => { if (!gone) { setOpen(null); setError(words(e)); } },
    );
    return () => { gone = true; };
  }, [docId, entryId, reading]);

  return (
    <section aria-label="Entry history" className="flex flex-col gap-1 rounded-2xl bg-shell-surface-active p-3">
      <div className="flex items-center justify-between gap-2 pl-1">
        <h3 className="m-0 text-[13px] font-semibold text-shell-text/70">Versions</h3>
        <RoundButton icon={X} label="Close history" onClick={onClose} />
      </div>
      {error && (
        <div className="flex flex-wrap items-center gap-2 px-1">
          <p role="alert" className="m-0 text-[13px] text-shell-danger">{error}</p>
          {!versions && <PillButton onClick={() => setTries((n) => n + 1)}>Try again</PillButton>}
        </div>
      )}
      {!versions && !error && <p className="m-0 px-1 text-[13px] text-shell-text/70">Loading...</p>}
      {versions?.length === 0 && <p className="m-0 px-1 text-[13px] text-shell-text/70">No earlier version is kept.</p>}
      <ul className="m-0 flex list-none flex-col p-0">
        {versions?.map((v, i) => {
          const shown = open?.index === v.index;
          return (
            <li key={v.index}>
              <button type="button" aria-expanded={shown} onClick={() => setOpen(shown ? null : { index: v.index, text: null })}
                className="flex min-h-9 w-full items-center gap-3 rounded-lg px-2 text-left text-[13px] text-shell-text outline-none hover:bg-shell-surface-hover focus-visible:ring-2 focus-visible:ring-inset focus-visible:ring-accent max-md:min-h-11">
                <span className="shrink-0 font-semibold">Version {v.index + 1}{i === 0 ? " (now)" : ""}</span>
                <span className="min-w-0 truncate text-shell-text/70">{[v.editor, when(v.createdAt)].filter(Boolean).join(", ")}</span>
              </button>
              {shown && (
                <p className="m-0 whitespace-pre-wrap rounded-lg bg-shell-bg px-3 py-2 text-sm text-shell-text [overflow-wrap:anywhere]">{open.text ?? "Loading..."}</p>
              )}
            </li>
          );
        })}
      </ul>
    </section>
  );
}
