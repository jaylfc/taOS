import { useState } from "react";
import { Dialog, PillButton } from "@/components/look";
import { Input, Label } from "@/components/ui";
import { describeSchedule, otherZone } from "./TasksApp.schedule";
import { PresetStep } from "./TasksApp.preset";
import type { Preset } from "./TasksApp.types";

type Props = {
  open: boolean;
  editingId: number | null;
  formName: string;
  formAgent: string;
  formSchedule: string;
  /** The zone the schedule counts in. */
  timezone: string;
  formCommand: string;
  formDesc: string;
  agents: string[];
  agentsFailed: boolean;
  presets: Preset[];
  formError: string | null;
  submitting: boolean;
  onChange: (field: string, value: string) => void;
  onSave: () => void;
  onClose: () => void;
  onApplyPreset: (preset: Preset, agentName: string) => Promise<string | null>;
};

const fieldClass =
  "flex h-11 w-full rounded-xl border-0 bg-shell-surface-active px-3 py-2 text-sm text-shell-text outline-none placeholder:text-shell-text/70 focus-visible:ring-2 focus-visible:ring-accent";

/** Mounted only while it is open, so every opening starts at the first step. */
export function RoutineDialog(props: Props) {
  return props.open ? <OpenDialog {...props} /> : null;
}

function OpenDialog({
  editingId, formName, formAgent, formSchedule, timezone, formCommand, formDesc,
  agents, agentsFailed, presets, formError, submitting,
  onChange, onSave, onClose, onApplyPreset,
}: Props) {
  const [preset, setPreset] = useState<Preset | null>(null);
  const [adding, setAdding] = useState(false);
  if (preset) {
    return (
      <Dialog title={preset.name} onClose={onClose} busy={adding}>
        <PresetStep
          preset={preset} agents={agents} agentsFailed={agentsFailed} fieldClass={fieldClass}
          busy={adding} setBusy={setAdding} onApply={onApplyPreset} onBack={() => setPreset(null)}
        />
      </Dialog>
    );
  }
  // A removed agent stays selectable, or saving would look like another choice.
  const choices = formAgent && !agents.includes(formAgent) ? [formAgent, ...agents] : agents;
  const title = editingId != null ? "Edit routine" : "New routine";
  const scheduleHint = describeSchedule(formSchedule);
  const zone = otherZone(formSchedule, timezone);
  return (
    <Dialog title={title} onClose={onClose} busy={submitting} label={title}>
      <div className="space-y-3">
        {!editingId && presets.length > 0 && (
          <div className="space-y-2">
            <p className="text-xs font-medium text-shell-text/70">Presets</p>
            <div className="flex flex-wrap gap-2">
              {presets.map((preset) => (
                <PillButton key={preset.id ?? preset.name} disabled={submitting} onClick={() => setPreset(preset)}>
                  {preset.name}
                </PillButton>
              ))}
            </div>
          </div>
        )}
        <div className="space-y-1.5">
          <Label htmlFor="task-name">Name</Label>
          <Input id="task-name" type="text" value={formName} onChange={(e) => onChange("name", e.target.value)} placeholder="My Routine" autoFocus className={fieldClass} />
        </div>
        <div className="space-y-1.5">
          <Label htmlFor="task-agent">Agent (optional)</Label>
          <select
            id="task-agent"
            value={formAgent}
            onChange={(e) => onChange("agent", e.target.value)}
            className={fieldClass}
          >
            <option value="">None</option>
            {choices.map((a) => (
              <option key={a} value={a}>{a}</option>
            ))}
          </select>
          {agentsFailed && <p className="text-xs text-shell-text/70">The agents could not be read.</p>}
        </div>
        <div className="space-y-1.5">
          <Label htmlFor="task-schedule">Schedule (cron)</Label>
          <Input id="task-schedule" type="text" value={formSchedule} onChange={(e) => onChange("schedule", e.target.value)} placeholder="0 9 * * *" className={`${fieldClass} font-mono`} />
          {scheduleHint && <p className="text-xs text-shell-text/70">{scheduleHint}</p>}
          {zone && <p className="text-xs text-shell-text/70">Times are in {zone}.</p>}
        </div>
        <div className="space-y-1.5">
          <Label htmlFor="task-command">Command</Label>
          <Input id="task-command" type="text" value={formCommand} onChange={(e) => onChange("command", e.target.value)} placeholder="summarize --last 24h" className={`${fieldClass} font-mono`} />
        </div>
        <div className="space-y-1.5">
          <Label htmlFor="task-desc">Description</Label>
          <Input id="task-desc" type="text" value={formDesc} onChange={(e) => onChange("desc", e.target.value)} placeholder="Optional description" className={fieldClass} />
        </div>
        {formError && <div role="alert" className="text-xs text-shell-danger">{formError}</div>}
      </div>
      <div className="flex items-center justify-end gap-2">
        <PillButton onClick={onClose} disabled={submitting}>Cancel</PillButton>
        <PillButton variant="primary" onClick={onSave} disabled={submitting || !formName.trim() || !formSchedule.trim() || !formCommand.trim()}>
          {submitting ? "Saving..." : editingId != null ? "Save Changes" : "Add Routine"}
        </PillButton>
      </div>
    </Dialog>
  );
}
