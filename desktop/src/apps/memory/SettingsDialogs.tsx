import { useState } from "react";
import { Check } from "lucide-react";
import { Dialog, PillButton, SearchField } from "@/components/look";
import { cn } from "@/lib/utils";
import { sayWhy } from "./api";
import { FIELD, MUTED, Note } from "./parts";
import type { SettingsState } from "./use-settings";

const SHOWN = 60;

/** Choosing the model memory uses, from those the providers list. */
export function ModelDialog({ state, current, onClose }: {
  state: SettingsState; current: string | null; onClose: () => void;
}) {
  const [query, setQuery] = useState("");
  const { choices } = state;
  const found = (choices.data ?? []).filter((c) => c.toLowerCase().includes(query.toLowerCase()));
  const busy = state.busy === "model";
  return (
    <Dialog title="Memory model" onClose={onClose} busy={busy}
      actions={<PillButton disabled={busy} onClick={onClose}>Cancel</PillButton>}>
      <SearchField label="Search models" placeholder="Search models" value={query} onChange={setQuery} />
      {state.said.error && <Note tone="danger" title={state.said.error} />}
      {choices.error && <Note tone="danger" title="The models could not be read" detail={sayWhy(choices.error)}
        button="Try again" onPress={choices.reload} />}
      {!choices.error && found.length === 0 && (
        <p role="status" className={cn("m-0 text-center text-sm", MUTED)}>
          {choices.data ? "No model found" : "Asking the providers..."}
        </p>
      )}
      <ul className="m-0 flex flex-col p-0">
        {found.slice(0, SHOWN).map((m) => (
          <li key={m} className="list-none">
            <button type="button" disabled={busy} aria-pressed={current === m}
              onClick={() => void state.setModel(m).then((ok) => { if (ok) onClose(); })}
              className="flex min-h-11 w-full items-center gap-3 rounded-xl px-2 text-left text-sm font-semibold outline-none hover:bg-shell-surface-hover focus-visible:ring-2 focus-visible:ring-inset focus-visible:ring-accent">
              <span className="min-w-0 flex-1 [overflow-wrap:anywhere]">{m}</span>
              {current === m && <Check aria-hidden="true" size={18} className="text-accent-strong" />}
            </button>
          </li>
        ))}
      </ul>
      {found.length > SHOWN && <p className={cn("m-0 text-xs", MUTED)}>{found.length - SHOWN} more. Search to narrow the list.</p>}
    </Dialog>
  );
}

/** The one place an address is typed: a memory service on another computer. */
export function ServiceDialog({ state, onClose }: { state: SettingsState; onClose: () => void }) {
  const [address, setAddress] = useState("");
  const [wrong, setWrong] = useState("");
  const busy = state.busy === "service";
  const connect = () => {
    const url = address.trim();
    let host = "";
    try {
      host = /^https?:\/\//i.test(url) ? new URL(url).host : "";
    } catch { /* told below */ }
    if (!host) {
      setWrong("Type a whole address, beginning with http:// or https://.");
      return;
    }
    void state.connect(url).then((ok) => { if (ok) onClose(); });
  };
  const error = wrong || state.said.error;
  return (
    <Dialog title="Memory on another computer" onClose={onClose} busy={busy} actions={
      <>
        <PillButton disabled={busy} onClick={onClose}>Cancel</PillButton>
        <PillButton variant="primary" disabled={busy || !address.trim()} onClick={connect}>
          {busy ? "Connecting..." : "Use this service"}
        </PillButton>
      </>}>
      <p className={cn("m-0 text-sm", MUTED)}>
        New memories go to that service from now on. What is kept here stays here; it is not copied over. The address is
        saved even if nothing answers there.
      </p>
      <input autoFocus aria-label="Address of the memory service" placeholder="http://computer-name:7900" type="url"
        autoComplete="off" autoCapitalize="none" value={address} className={cn(FIELD, "w-full")}
        onChange={(e) => { setAddress(e.target.value); setWrong(""); }}
        onKeyDown={(e) => { if (e.key === "Enter" && !busy && address.trim()) connect(); }} />
      {error && <Note tone="danger" title={error} />}
    </Dialog>
  );
}
