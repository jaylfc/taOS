import { useState } from "react";
import { PillButton, Toggle } from "@/components/look";
import { AREA, FIELD, HEADING } from "@/apps/agents/look";
import type { PersonaSelection } from "./types";

export function PersonaCreate({ onSelect }: { onSelect: (s: PersonaSelection) => void }) {
  const [soul, setSoul] = useState("");
  const [agentMd, setAgentMd] = useState("");
  const [save, setSave] = useState(false);
  const [saveName, setSaveName] = useState("");

  return (
    <div className="flex flex-col gap-3">
      <label className="flex flex-col gap-1">
        <span className={HEADING}>Soul (identity)</span>
        <textarea
          aria-label="Soul (identity)"
          value={soul}
          onChange={(e) => setSoul(e.target.value)}
          rows={6}
          className={`${AREA} font-mono`}
          placeholder="You are…"
        />
      </label>
      <label className="flex flex-col gap-1">
        <span className={HEADING}>Agent.md (operational rules)</span>
        <textarea
          aria-label="Agent.md (operational rules)"
          value={agentMd}
          onChange={(e) => setAgentMd(e.target.value)}
          rows={5}
          className={`${AREA} font-mono`}
          placeholder="Guardrails, project context, tool guidance…"
        />
      </label>
      <div className="flex items-center justify-between gap-3 text-sm">
        <span>Save to my persona library for reuse</span>
        <Toggle label="Save to my persona library for reuse" checked={save} onChange={setSave} />
      </div>
      {save && (
        <input
          aria-label="Persona library name"
          value={saveName}
          onChange={(e) => setSaveName(e.target.value)}
          placeholder="Name for your library entry"
          className={FIELD}
        />
      )}
      <PillButton
        variant="primary"
        className="self-start"
        disabled={!soul.trim() && !agentMd.trim()}
        onClick={() =>
          onSelect({
            kind: "custom",
            soul_md: soul,
            agent_md: agentMd,
            save_to_library: save ? { name: saveName || "Untitled" } : undefined,
          })
        }
      >
        Use this persona
      </PillButton>
    </div>
  );
}
