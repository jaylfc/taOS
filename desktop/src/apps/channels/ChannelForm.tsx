import { useState, type FormEvent } from "react";
import { Dialog, PillButton } from "@/components/look";
import { DANGER_TEXT, FIELD, QUIET_TEXT } from "../agents/look";
import { saveChannel, words } from "./api";
import { FormRow } from "./FormRow";
import { held, mayShow, typedHidden } from "./model";
import { SecretField, type Choice } from "./SecretField";
import type { Channel, Everything, Field, Kind } from "./types";

type Values = Record<string, string>;
const startValues = (k: Kind | undefined, c?: Channel): Values =>
  Object.fromEntries((k?.fields ?? []).filter((f) => f.type !== "secret").map((f) => [f.name, !mayShow(f) ? "" : c ? held(c, f.name) : f.start]));
const startChoices = (k: Kind | undefined, c?: Channel): Record<string, Choice> =>
  Object.fromEntries((k?.fields ?? []).filter((f) => f.type === "secret")
    .map((f) => [f.name, { use: held(c, f.name) ? "keep" : f.required ? "new" : "none", token: "" }]));

/** Adds a channel, or changes `channel`. What is typed lives only as long as this dialog. */
export function ChannelForm({ all, channel, onSaved, onClose }: {
  all: Everything;
  channel?: Channel;
  onSaved: (id: number, check: boolean) => void;
  onClose: () => void;
}) {
  // a person who may not set a secret cannot add a kind that needs one
  const closed = (k: Kind) => !all.secrets && k.fields.some((f) => f.type === "secret" && f.required);
  const first = channel ? all.kinds.find((k) => k.id === channel.kind) : [...all.kinds].sort((a, b) => +a.advanced - +b.advanced).find((k) => !closed(k));
  const [agent, setAgent] = useState(channel?.agent ?? "");
  const [kind, setKind] = useState(first);
  const [values, setValues] = useState(() => startValues(first, channel));
  const [choices, setChoices] = useState(() => startChoices(first, channel));
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const replaced = !channel && all.channels.find((c) => c.agent === agent && c.kind === kind?.id);

  function pick(id: string) {
    const k = all.kinds.find((x) => x.id === id);
    setKind(k);
    setValues(startValues(k));
    setChoices(startChoices(k));
    setError(null);
  }

  /** The settings to save, or a sentence about what is wrong. */
  function read(fields: Field[]): { config: Record<string, unknown>; tokens: Values } | string {
    const config: Record<string, unknown> = { ...channel?.config };
    const tokens: Values = {};
    for (const f of fields) {
      const c = choices[f.name];
      const typed = (c ? c.token : values[f.name] ?? "").trim();
      if (c) {
        if (c.use === "saved") config[f.name] = c.name;
        else if (c.use === "none") delete config[f.name];
        else if (c.use === "new" && typed) tokens[f.name] = typed;
        else if (c.use === "new" && all.secrets) return `Fill in New ${f.label}.`;
      } else if (typed) {
        const n = Number(typed);
        if (f.type === "number" && !(Number.isInteger(n) && n > 0 && n < 65536)) return `${f.label} must be a number from 1 to 65535.`;
        config[f.name] = f.type === "number" ? n : typed;
      } else if (mayShow(f) || !held(channel, f.name)) { // a hidden value left empty is kept
        if (f.required) return `Fill in ${f.label}.`;
        delete config[f.name];
      }
    }
    return { config, tokens };
  }

  async function save(e: FormEvent) {
    e.preventDefault();
    if (busy || !kind || !agent) return;
    const what = read(kind.fields);
    if (typeof what === "string") return setError(what);
    setBusy(true);
    setError(null);
    try {
      const { id, check } = await saveChannel({ agent, kind: kind.id, ...what, off: !!channel && !channel.enabled });
      onSaved(id, check);
    } catch (err) {
      setError(words(err));
      setBusy(false);
    }
  }

  const option = (k: Kind) => <option key={k.id} value={k.id} disabled={closed(k)}>{k.name}{closed(k) ? " (administrator only)" : ""}</option>;
  return (
    <Dialog title={channel ? `Change ${kind?.name}` : "Add channel"} onClose={onClose} busy={busy} actions={
      <>
        <PillButton onClick={onClose} disabled={busy}>Cancel</PillButton>
        <PillButton variant="primary" type="submit" form="channel-form" disabled={busy || !kind || !agent}>
          {busy ? "Saving..." : channel ? "Save" : replaced ? "Replace channel" : "Add channel"}
        </PillButton>
      </>
    }>
      <form id="channel-form" onSubmit={(e) => void save(e)} className="flex flex-col gap-4">
        {!channel && (
          <>
            <FormRow label="Agent" help={all.agents.length ? undefined : "A channel needs an agent, and there is none yet."}>
              {(id) => (
                <select id={id} className={FIELD} value={agent} onChange={(e) => setAgent(e.target.value)}>
                  <option value="">Choose an agent</option>
                  {all.agents.map((a) => <option key={a.name} value={a.name}>{a.title}</option>)}
                </select>
              )}
            </FormRow>
            <FormRow label="Kind" help={kind?.description}>
              {(id) => (
                <select id={id} className={FIELD} value={kind?.id ?? ""} onChange={(e) => pick(e.target.value)}>
                  <optgroup label="Easy setup">{all.kinds.filter((k) => !k.advanced).map(option)}</optgroup>
                  <optgroup label="Advanced">{all.kinds.filter((k) => k.advanced).map(option)}</optgroup>
                </select>
              )}
            </FormRow>
          </>
        )}
        {replaced && <p role="note" className="m-0 text-[13px] text-warning-text">This agent has this channel already. Adding it replaces what is saved, and switches it on.</p>}
        {kind?.fields.map((f) => choices[f.name] ? (
          <SecretField key={`${kind.id} ${f.name}`} field={f} kind={kind.id} choice={choices[f.name]!} saved={!!held(channel, f.name)} secrets={all.secrets}
            onChange={(c) => setChoices((was) => ({ ...was, [f.name]: c }))} />
        ) : (
          <FormRow key={`${kind.id} ${f.name}`} label={f.required ? f.label : `${f.label} (optional)`}
            help={!mayShow(f) && held(channel, f.name) ? "Set, not shown. Leave empty to keep it." : typedHidden(f) ? "Hidden, because it can hold a key." : undefined}>
            {(id) => (
              <input id={id} type={typedHidden(f) ? "password" : "text"} inputMode={f.type === "number" ? "numeric" : f.type === "url" ? "url" : undefined}
                autoComplete="off" className={FIELD} value={values[f.name] ?? ""} onChange={(e) => setValues((was) => ({ ...was, [f.name]: e.target.value }))} />
            )}
          </FormRow>
        ))}
        {!channel && <p className={`m-0 text-[13px] ${QUIET_TEXT}`}>Saving a channel does not start it yet.</p>}
        {error && <p role="alert" className={`m-0 text-sm ${DANGER_TEXT}`}>{error}</p>}
      </form>
    </Dialog>
  );
}
