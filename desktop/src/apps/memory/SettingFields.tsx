import { Toggle } from "@/components/look";
import { cn } from "@/lib/utils";
import { CARD, FIELD, MUTED, Row } from "./parts";
import type { SettingsState } from "./use-settings";
import { title } from "./words";

/** The settings the service describes, each with the control its type asks for. */
export function SettingFields({ state }: { state: SettingsState }) {
  return (
    <ul aria-label="Behaviour" className={cn("m-0", CARD)}>
      {state.fields.map((f) => {
        const note = f.problem || f.hint || (f.secret ? "Set values are never shown. Type to replace." : "");
        const hintId = note ? `memory-${f.key}-hint` : undefined;
        const control = f.kind === "bool" ? (
          <Toggle label={f.title} checked={f.value === true} disabled={!!state.busy} onChange={(on) => state.edit(f.key, on)} />
        ) : f.kind === "choice" ? (
          <select aria-label={f.title} value={String(f.value ?? "")} disabled={!!state.busy}
            onChange={(e) => state.edit(f.key, e.target.value)} className={cn(FIELD, "w-48 max-md:w-full")}>
            {!f.choices.includes(String(f.value)) && <option value={String(f.value ?? "")}>{title(String(f.value ?? "Not set"))}</option>}
            {f.choices.map((c) => <option key={c} value={c}>{title(c)}</option>)}
          </select>
        ) : (
          <input aria-label={f.title} aria-describedby={hintId} aria-invalid={!!f.problem} disabled={!!state.busy}
            type={f.secret ? "password" : "text"} inputMode={f.kind === "number" ? "decimal" : undefined}
            autoComplete="off" value={String(f.value)} onChange={(e) => state.edit(f.key, e.target.value)}
            className={cn(FIELD, "w-48 max-md:w-full", f.problem && "ring-2 ring-shell-danger")} />
        );
        return (
          <Row key={f.key} title={f.title} end={control} detail={
            <>
              {f.help}
              {note && <span id={hintId} className={cn("block", f.problem ? "text-shell-danger" : MUTED)}>{note}</span>}
            </>} />
        );
      })}
    </ul>
  );
}
