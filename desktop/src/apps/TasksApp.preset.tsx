import { useState } from "react";
import { PillButton } from "@/components/look";
import { Label } from "@/components/ui";
import { describeSchedule } from "./TasksApp.schedule";
import type { Preset } from "./TasksApp.types";

/** What came of it, in words: some may be there already. */
export function presetResult(preset: Preset, answer: { tasks_created?: number; already_applied?: boolean; skipped_cannot_run?: number } | null): string {
  const made = answer?.tasks_created ?? 0;
  const cannot = answer?.skipped_cannot_run ?? 0;
  const first = made > 0
    ? `${preset.name}: ${made} ${made === 1 ? "routine" : "routines"} added.`
    : answer?.already_applied
      ? `${preset.name} was added for this agent before.`
      : `${preset.name}: nothing was added.`;
  return cannot > 0 ? `${first} ${cannot} cannot run on this controller.` : first;
}

type Props = {
  preset: Preset;
  agents: string[];
  agentsFailed: boolean;
  fieldClass: string;
  busy: boolean;
  setBusy: (busy: boolean) => void;
  onApply: (preset: Preset, agentName: string) => Promise<string | null>;
  onBack: () => void;
};

/** Second step of "New routine": what the preset adds, and for which agent. */
export function PresetStep({ preset, agents, agentsFailed, fieldClass, busy, setBusy, onApply, onBack }: Props) {
  const [picked, setPicked] = useState("");
  // the list may arrive after this step has opened
  const agent = agents.includes(picked) ? picked : agents[0] ?? "";
  const [problem, setProblem] = useState<string | null>(null);

  async function apply() {
    setBusy(true);
    setProblem(null);
    const failed = await onApply(preset, agent);
    if (failed === null) return; // the dialog is gone
    setProblem(failed);
    setBusy(false);
  }

  return (
    <>
      {preset.description && <p className="text-sm text-shell-text/70">{preset.description}</p>}
      {preset.tasks && preset.tasks.length > 0 && (
        <ul className="m-0 flex list-none flex-col gap-2 p-0" aria-label="Routines of this preset">
          {preset.tasks.map((t) => (
            <li key={`${t.name} ${t.schedule}`} className="text-sm">
              <span className="font-medium">{t.name}</span>
              <span className="block text-[13px] text-shell-text/70">{describeSchedule(t.schedule) ?? t.schedule}</span>
            </li>
          ))}
        </ul>
      )}
      <div className="space-y-1.5">
        <Label htmlFor="preset-agent">Agent</Label>
        <select id="preset-agent" value={agent} disabled={busy} onChange={(e) => setPicked(e.target.value)} className={fieldClass}>
          {agents.length === 0 && <option value="">No agent</option>}
          {agents.map((a) => <option key={a} value={a}>{a}</option>)}
        </select>
        {agents.length === 0 && (
          <p className="text-xs text-shell-text/70">
            {agentsFailed ? "The agents could not be read." : "A preset needs an agent. Create one first."}
          </p>
        )}
      </div>
      {problem && <div role="alert" className="text-xs text-shell-danger">{problem}</div>}
      <div className="flex items-center justify-end gap-2">
        <PillButton onClick={onBack} disabled={busy}>Back</PillButton>
        <PillButton variant="primary" onClick={() => void apply()} disabled={busy || !agent}>
          {busy ? "Adding..." : "Add preset"}
        </PillButton>
      </div>
    </>
  );
}
