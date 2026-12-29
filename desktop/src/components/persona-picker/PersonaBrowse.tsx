import { useEffect, useRef, useState } from "react";
import { ChevronLeft } from "lucide-react";
import { PersonRow, PillButton, SearchField, useCompact } from "@/components/look";
import { CARD, DANGER_TEXT, FIELD, QUIET_TEXT } from "@/apps/agents/look";
import { PersonaPreview, type PersonaDetail } from "./PersonaPreview";
import { fetchLibrary, fetchPersonaDetail } from "@/lib/personas-api";
import type { PersonaSource, PersonaSummary, PersonaSelection } from "./types";

const SOURCE_OPTIONS: { value: PersonaSource | ""; label: string }[] = [
  { value: "", label: "All sources" },
  { value: "builtin", label: "Built-in" },
  { value: "awesome-openclaw", label: "awesome-openclaw" },
  { value: "prompt-library", label: "prompt-library" },
  { value: "user", label: "My library" },
];

// Short human label for a source tag.
const SOURCE_LABEL: Record<string, string> = {
  builtin: "Built-in",
  "awesome-openclaw": "OpenClaw",
  "prompt-library": "Library",
  user: "Mine",
};

/** Below this width of the picker the preview is its own step. */
const NARROW = 520;

export function PersonaBrowse({ onSelect }: { onSelect: (s: PersonaSelection) => void }) {
  const [source, setSource] = useState<PersonaSource | "">("");
  const [q, setQ] = useState("");
  const [personas, setPersonas] = useState<PersonaSummary[]>([]);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [attempt, setAttempt] = useState(0);

  const [selected, setSelected] = useState<PersonaSummary | null>(null);
  const [detailLoading, setDetailLoading] = useState(false);
  const [detailError, setDetailError] = useState<string | null>(null);
  const [detail, setDetail] = useState<PersonaDetail | null>(null);

  const root = useRef<HTMLDivElement>(null);
  const narrow = useCompact(root, NARROW);
  // The row to give the focus back to after the preview step.
  const [returnTo, setReturnTo] = useState<string | null>(null);
  useEffect(() => {
    if (!returnTo) return;
    root.current?.querySelector<HTMLButtonElement>(`button[aria-label="${CSS.escape(returnTo)}"]`)?.focus();
    setReturnTo(null);
  }, [returnTo]);

  useEffect(() => {
    setLoading(true);
    setError(null);
    fetchLibrary({ source: source || undefined, q: q || undefined })
      .then(setPersonas)
      .catch((e) => {
        setPersonas([]);
        setError(e instanceof Error ? e.message : String(e));
      })
      .finally(() => setLoading(false));
  }, [source, q, attempt]);

  function handleSelect(persona: PersonaSummary) {
    setSelected(persona);
    setDetail(null);
    setDetailError(null);
    setDetailLoading(true);
    fetchPersonaDetail(persona.source, persona.id)
      .then(setDetail)
      .catch((e) => setDetailError(String(e)))
      .finally(() => setDetailLoading(false));
  }

  function handleUse() {
    if (!detail) return;
    onSelect({
      kind: "library",
      source_persona_id: `${detail.source}:${detail.id}`,
      soul_md: detail.soul_md,
      agent_md: detail.agent_md ?? "",
    });
  }

  const inPreview = narrow && selected !== null;

  return (
    <div ref={root} className={narrow ? "flex flex-col gap-3" : "flex h-[19rem] min-h-0 gap-3"}>
      {!inPreview && (
        <div className={narrow ? "flex w-full flex-col gap-2" : "flex min-h-0 w-60 shrink-0 flex-col gap-2"}>
          <SearchField label="Search personas" placeholder="Search personas" value={q} onChange={setQ} />
          <select
            aria-label="Filter by source"
            value={source}
            onChange={(e) => setSource(e.target.value as PersonaSource | "")}
            className={`${FIELD} shrink-0`}
          >
            {SOURCE_OPTIONS.map((o) => (
              <option key={o.value} value={o.value}>{o.label}</option>
            ))}
          </select>

          {error && (
            <div role="alert" className={`flex flex-col items-start gap-2 text-sm ${DANGER_TEXT}`}>
              <span>{error}</span>
              <PillButton onClick={() => setAttempt((n) => n + 1)}>Try again</PillButton>
            </div>
          )}

          <ul aria-label="Persona list" className={`m-0 flex list-none flex-col gap-1 p-0 ${narrow ? "" : "min-h-0 overflow-y-auto"}`}>
            {loading && <li className={`py-6 text-center text-sm ${QUIET_TEXT}`}>Loading...</li>}
            {!loading && personas.length === 0 && !error && (
              <li className={`py-6 text-center text-sm ${QUIET_TEXT}`}>No personas found.</li>
            )}
            {personas.map((p) => (
              <li key={`${p.source}:${p.id}`}>
                <PersonRow
                  id={`${p.source}:${p.id}`}
                  name={p.name}
                  status={SOURCE_LABEL[p.source] ?? p.source}
                  selected={selected?.id === p.id && selected?.source === p.source}
                  onClick={() => handleSelect(p)}
                />
              </li>
            ))}
          </ul>
        </div>
      )}

      {(!narrow || inPreview) && (
        <div className={`flex min-w-0 flex-1 flex-col gap-2.5 ${narrow ? "max-h-[60vh]" : ""}`}>
          {inPreview && (
            <PillButton
              autoFocus
              icon={ChevronLeft}
              className="self-start"
              onClick={() => {
                setReturnTo(selected.name);
                setSelected(null);
              }}
            >
              Back to the list
            </PillButton>
          )}
          {selected ? (
            <PersonaPreview
              persona={selected}
              source={SOURCE_LABEL[selected.source] ?? selected.source}
              detail={detail}
              loading={detailLoading}
              error={detailError}
              onUse={handleUse}
            />
          ) : (
            <div className={`${CARD} flex flex-1 items-center justify-center p-4 text-center text-sm ${QUIET_TEXT}`}>
              Select a persona to preview it.
            </div>
          )}
        </div>
      )}
    </div>
  );
}
