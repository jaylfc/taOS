import { useCallback, useEffect, useRef, useState } from "react";
import { Plus } from "lucide-react";
import { Dialog, PillButton, SideList, useCompact } from "@/components/look";
import { DANGER_TEXT, QUIET_TEXT } from "./agents/look";
import { getEverything, removeChannel, switchChannel, words } from "./channels/api";
import { ChannelDetail } from "./channels/ChannelDetail";
import { ChannelForm } from "./channels/ChannelForm";
import { ChannelRow } from "./channels/ChannelRow";
import type { Channel, Everything } from "./channels/types";

export function ChannelsApp({ windowId: _windowId }: { windowId: string }) {
  const root = useRef<HTMLDivElement>(null);
  const compact = useCompact(root);
  const [all, setAll] = useState<Everything | null>(null);
  const [failed, setFailed] = useState(false);
  const [open, setOpen] = useState<number | null>(null);
  const [query, setQuery] = useState("");
  const [form, setForm] = useState<{ channel?: Channel } | null>(null);
  const [removing, setRemoving] = useState<Channel | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const load = useCallback(async () => {
    try {
      setAll(await getEverything());
      setFailed(false);
    } catch {
      setFailed(true); // what was read before stays
    }
  }, []);
  useEffect(() => { void load(); }, [load]);

  /** Does it, then reads the list again, also when it is not known whether it was done. */
  async function run(work: () => Promise<unknown>) {
    if (busy) return;
    setBusy(true);
    setError(null);
    try {
      await work();
    } catch (e) {
      setError(words(e));
    }
    setRemoving(null);
    await load();
    setBusy(false);
  }

  const channel = all?.channels.find((c) => c.id === open);
  const title = (agent: string) => all?.agents.find((a) => a.name === agent)?.title ?? agent;
  const kindName = (id: string) => all?.kinds.find((k) => k.id === id)?.name ?? id;
  const flip = (c: Channel) => void run(() => switchChannel(c.id, !c.enabled));
  const editOf = (c: Channel) => (all?.kinds.find((k) => k.id === c.kind)?.fields.length ? () => setForm({ channel: c }) : undefined);
  const ask = (c: Channel) => { setError(null); setRemoving(c); };

  const q = query.trim().toLowerCase();
  const groups = new Map<string, Channel[]>();
  for (const c of all?.channels ?? []) {
    if (`${title(c.agent)} ${kindName(c.kind)}`.toLowerCase().includes(q)) groups.set(c.agent, [...(groups.get(c.agent) ?? []), c]);
  }

  const again = (
    <div role="alert" className="flex flex-col items-start gap-2 px-2.5 py-2">
      <p className="m-0 text-sm">{all ? "The list could not be read again. It may be out of date." : "The channels could not be read."}</p>
      <PillButton onClick={() => void load()}>Try again</PillButton>
    </div>
  );
  const problem = error && <p role="alert" className={`m-0 px-4 pt-3 text-sm ${DANGER_TEXT}`}>{error}</p>;

  const add = all ? { actionIcon: Plus, actionLabel: "Add channel", onAction: () => setForm({}) } : { actionIcon: undefined };
  const list = (
    <SideList title="Channels" {...add}
      query={query} onQueryChange={all?.channels.length ? setQuery : undefined} searchPlaceholder="Search">
      {failed ? again : !all && <p role="status" className={`m-0 px-2.5 py-2 text-sm ${QUIET_TEXT}`}>Loading channels...</p>}
      {all && all.channels.length === 0 && (
        <div className="flex flex-col items-start gap-2.5 px-2.5 py-2">
          <p className={`m-0 text-sm ${QUIET_TEXT}`}>A channel lets people reach an agent from another app, such as email.</p>
          <PillButton variant="primary" onClick={() => setForm({})}>Add channel</PillButton>
        </div>
      )}
      {all && all.channels.length > 0 && groups.size === 0 && <p className={`m-0 px-2.5 py-2 text-sm ${QUIET_TEXT}`}>No channel matches.</p>}
      {all && [...groups].map(([agent, channels]) => (
        <section key={agent} aria-label={title(agent)} className="mb-2">
          <h3 className="m-0 truncate px-2.5 py-1 text-[13px] font-semibold text-shell-text/70">{title(agent)}</h3>
          <ul className="m-0 flex flex-col gap-0.5 p-0">
            {channels.map((c) => (
              <ChannelRow key={c.id} channel={c} all={all} selected={c.id === open} onOpen={() => { setError(null); setOpen(c.id); }}
                onSwitch={() => flip(c)} onEdit={editOf(c)} onRemove={() => ask(c)} />
            ))}
          </ul>
        </section>
      ))}
    </SideList>
  );
  const page = all && channel && (
    <ChannelDetail key={channel.id} channel={channel} all={all} busy={busy} onBack={compact ? () => setOpen(null) : undefined}
      onSwitch={() => flip(channel)} onEdit={editOf(channel)} onRemove={() => ask(channel)} />
  );

  return (
    <div ref={root} className="flex h-full min-h-0 overflow-hidden bg-shell-bg text-shell-text">
      {(!compact || !page) && (compact ? <div className="flex min-w-0 flex-1 flex-col bg-shell-bg-deep">{problem}<div className="min-h-0 flex-1">{list}</div></div> : list)}
      {(!compact || page) && (
        <main className="flex min-h-0 min-w-0 flex-1 flex-col">
          {problem}
          <div className="min-h-0 flex-1">
            {page || (!!all?.channels.length && <p className={`m-0 flex h-full items-center justify-center p-6 text-center text-sm ${QUIET_TEXT}`}>Choose a channel to see its state and change it.</p>)}
          </div>
        </main>
      )}
      {all && form && (
        <ChannelForm all={all} channel={form.channel} onClose={() => setForm(null)} onSaved={(id, check) => {
          setForm(null);
          setOpen(id);
          setError(check ? "Saved, but it may be switched on now. Check the switch." : null);
          void load();
        }} />
      )}
      {removing && (
        <Dialog title={`Remove ${kindName(removing.kind)}?`} onClose={() => setRemoving(null)} busy={busy} actions={
          <>
            <PillButton onClick={() => setRemoving(null)} disabled={busy}>Cancel</PillButton>
            <PillButton variant="primary" onClick={() => void run(() => removeChannel(removing))} disabled={busy}>{busy ? "Removing..." : "Remove channel"}</PillButton>
          </>
        }>
          <p className="m-0 text-sm text-shell-text/80">Its settings for {title(removing.agent)} are deleted. A token stays in Secrets.</p>
        </Dialog>
      )}
    </div>
  );
}
