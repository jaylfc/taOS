import { useEffect, useState } from "react";
import { Dialog, PillButton } from "@/components/look";
import { AREA, HEADING } from "@/apps/agents/look";
import { PersonaPicker } from "../persona-picker/PersonaPicker";
import type { PersonaSelection } from "../persona-picker/types";

interface PersonaTabProps {
  agent: {
    name: string;
    soul_md?: string;
    agent_md?: string;
    source_persona_id?: string | null;
  };
  onUpdated: () => void;
}

export function PersonaTab({ agent, onUpdated }: PersonaTabProps) {
  const [soul, setSoul] = useState(agent.soul_md ?? "");
  const [agentMd, setAgentMd] = useState(agent.agent_md ?? "");
  const [saving, setSaving] = useState(false);
  const [showPicker, setShowPicker] = useState(false);
  const [pendingSelection, setPendingSelection] = useState<PersonaSelection | null>(null);

  useEffect(() => {
    setSoul(agent.soul_md ?? "");
    setAgentMd(agent.agent_md ?? "");
  }, [agent.name]);

  const save = async () => {
    setSaving(true);
    await fetch(`/api/agents/${agent.name}/persona`, {
      method: "PATCH",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ soul_md: soul, agent_md: agentMd }),
    });
    setSaving(false);
    onUpdated();
  };

  const confirmSwap = async () => {
    if (!pendingSelection) return;
    const patch =
      pendingSelection.kind === "blank"
        ? { soul_md: "", source_persona_id: null }
        : {
            soul_md: pendingSelection.soul_md,
            source_persona_id: pendingSelection.source_persona_id ?? null,
          };
    await fetch(`/api/agents/${agent.name}/persona`, {
      method: "PATCH",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(patch),
    });
    setSoul(patch.soul_md);
    setPendingSelection(null);
    setShowPicker(false);
    onUpdated();
  };

  const pendingName =
    pendingSelection?.kind === "blank"
      ? "Blank"
      : pendingSelection?.kind === "custom"
        ? "Custom"
        : (pendingSelection?.save_to_library?.name ?? pendingSelection?.source_persona_id ?? "this persona");

  const sourceLabel = agent.source_persona_id
    ? `From: ${agent.source_persona_id}`
    : soul || agentMd
      ? "Custom"
      : "Blank";

  const closePicker = () => {
    setPendingSelection(null);
    setShowPicker(false);
  };

  return (
    <div className="flex h-full flex-col gap-3 overflow-auto p-4">
      <div className="flex items-center justify-between gap-3">
        <span className={`min-w-0 truncate ${HEADING}`}>{sourceLabel}</span>
        <PillButton onClick={() => setShowPicker(true)}>Swap persona…</PillButton>
      </div>

      <label className="flex flex-col gap-1">
        <span className={HEADING}>Soul</span>
        <textarea
          value={soul}
          onChange={(e) => setSoul(e.target.value)}
          rows={10}
          className={`${AREA} resize-none font-mono text-xs`}
          aria-label="Agent soul (identity)"
        />
      </label>

      <label className="flex flex-col gap-1">
        <span className={HEADING}>Agent.md: operational rules</span>
        <textarea
          value={agentMd}
          onChange={(e) => setAgentMd(e.target.value)}
          rows={8}
          className={`${AREA} resize-none font-mono text-xs`}
          aria-label="Agent operational rules"
        />
      </label>

      <PillButton variant="primary" className="self-end" disabled={saving} onClick={save}>
        {saving ? "Saving…" : "Save"}
      </PillButton>

      {showPicker && (
        <Dialog
          title="Swap persona"
          onClose={closePicker}
          // the question on top takes Escape first
          busy={pendingSelection !== null}
          className="w-[40rem]"
          actions={<PillButton onClick={closePicker}>Close</PillButton>}
        >
          <PersonaPicker onSelect={setPendingSelection} />
        </Dialog>
      )}

      {pendingSelection && (
        <Dialog
          title="Replace the Soul?"
          onClose={() => setPendingSelection(null)}
          actions={
            <>
              <PillButton onClick={() => setPendingSelection(null)}>Cancel</PillButton>
              <PillButton variant="primary" onClick={confirmSwap}>Confirm</PillButton>
            </>
          }
        >
          <p className="m-0 text-sm">
            Replace Soul with <strong>{pendingName}</strong>? Agent.md stays as-is.
          </p>
        </Dialog>
      )}
    </div>
  );
}
