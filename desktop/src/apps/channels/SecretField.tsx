import { FIELD, QUIET_TEXT } from "../agents/look";
import { FormRow } from "./FormRow";
import type { Field } from "./types";

/** What is chosen for a secret: keep it, type a new one, or the name of a saved one. */
export interface Choice { use: "keep" | "new" | "none" | "saved"; name?: string; token: string }

export function SecretField({ field, choice, saved, secrets, kind, onChange }: {
  field: Field;
  choice: Choice;
  saved: boolean;
  /** null: this person may not save or choose secrets. */
  secrets: string[] | null;
  kind: string;
  onChange: (c: Choice) => void;
}) {
  const label = field.required ? field.label : `${field.label} (optional)`;
  if (!secrets) {
    return (
      <div className="flex flex-col gap-1">
        <span className="text-[13px] font-semibold text-shell-text/70">{label}</span>
        <span className={`text-[13px] ${QUIET_TEXT}`}>{saved ? "Saved. Only an administrator can change it." : "Only an administrator can set this."}</span>
      </div>
    );
  }
  return (
    <>
      <FormRow label={label}>
        {(id) => (
          <select id={id} className={FIELD} value={choice.use === "saved" ? `=${choice.name}` : choice.use}
            onChange={(e) => {
              const v = e.target.value;
              onChange(v[0] === "=" ? { use: "saved", name: v.slice(1), token: "" } : { use: v as Choice["use"], token: "" });
            }}>
            {saved && <option value="keep">Keep what is saved</option>}
            {!field.required && <option value="none">None</option>}
            <option value="new">Type a new one</option>
            {secrets.length > 0 && <optgroup label="From Secrets">{secrets.map((s) => <option key={s} value={`=${s}`}>{s}</option>)}</optgroup>}
          </select>
        )}
      </FormRow>
      {choice.use === "new" && (
        <FormRow label={`New ${field.label}`} help="It is kept in Secrets and never shown again.">
          {(id) => (
            <input id={id} type="password" autoComplete="new-password" className={FIELD} value={choice.token}
              placeholder={kind === "email" ? "username:password" : "Paste it here"} onChange={(e) => onChange({ use: "new", token: e.target.value })} />
          )}
        </FormRow>
      )}
    </>
  );
}
