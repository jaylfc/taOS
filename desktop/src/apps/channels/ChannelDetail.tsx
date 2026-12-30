import { ChevronLeft } from "lucide-react";
import { GroupCard, PillButton, RoundButton, Toggle } from "@/components/look";
import { QUIET_TEXT } from "../agents/look";
import { iconOf, settings, stateOf, TONE } from "./model";
import type { Channel, Everything } from "./types";

export function ChannelDetail({ channel, all, busy, onBack, onSwitch, onEdit, onRemove }: {
  channel: Channel;
  all: Everything;
  busy: boolean;
  onBack?: () => void;
  onSwitch: (on: boolean) => void;
  /** Not given for a kind with nothing to set up. */
  onEdit?: () => void;
  onRemove: () => void;
}) {
  const kind = all.kinds.find((k) => k.id === channel.kind);
  const Icon = iconOf(channel.kind);
  const state = stateOf(channel, all.running);
  const set = settings(channel, kind, all.secrets);
  return (
    <div className="h-full overflow-y-auto p-4 pb-8">
      <div className="mx-auto flex w-full max-w-2xl flex-col gap-4">
        <header className="flex items-center gap-3">
          {onBack && <RoundButton icon={ChevronLeft} label="Back to channels" onClick={onBack} />}
          <span aria-hidden="true" className="flex size-11 shrink-0 items-center justify-center rounded-full bg-shell-surface-active"><Icon size={20} /></span>
          <div className="min-w-0 flex-1">
            <h2 className="m-0 text-[17px] font-bold [overflow-wrap:anywhere]">{kind?.name ?? channel.kind}</h2>
            <p className={`m-0 text-[13px] [overflow-wrap:anywhere] ${QUIET_TEXT}`}>for {all.agents.find((a) => a.name === channel.agent)?.title ?? channel.agent}</p>
          </div>
        </header>
        <GroupCard label="State">
          <>
            <div className="min-w-0 flex-1">
              <p className={`m-0 text-sm font-semibold ${state.tone === "attention" ? TONE.attention : ""}`}>{state.word}</p>
              <p className={`m-0 text-[13px] ${QUIET_TEXT}`}>{state.detail}</p>
            </div>
            <Toggle label="Use this channel" checked={channel.enabled} onChange={onSwitch} disabled={busy} />
          </>
        </GroupCard>
        <h3 className="m-0 mt-1 px-1 text-[13px] font-semibold text-shell-text/70">Set up</h3>
        <GroupCard label="Set up">
          {set.length === 0 ? <p className={`m-0 text-sm ${QUIET_TEXT}`}>Nothing is set.</p> : set.map((s) => (
            <div key={s.label} className="flex w-full min-w-0 flex-wrap items-baseline justify-between gap-x-4 gap-y-0.5">
              <span className={`text-[13px] ${QUIET_TEXT}`}>{s.label}</span>
              <span className="min-w-0 text-sm [overflow-wrap:anywhere]">{s.text}</span>
            </div>
          ))}
        </GroupCard>
        <div className="flex flex-wrap gap-2">
          {onEdit && <PillButton onClick={onEdit} disabled={busy}>Change</PillButton>}
          <PillButton danger onClick={onRemove} disabled={busy}>Remove channel</PillButton>
        </div>
      </div>
    </div>
  );
}
