import { useMenu } from "@/components/look";
import { cn } from "@/lib/utils";
import { iconOf, stateOf, TONE } from "./model";
import type { Channel, Everything } from "./types";

export function ChannelRow({ channel, all, selected, onOpen, onSwitch, onEdit, onRemove }: {
  channel: Channel;
  all: Everything;
  selected: boolean;
  onOpen: () => void;
  onSwitch: () => void;
  onEdit?: () => void;
  onRemove: () => void;
}) {
  const menu = useMenu(() => [
    { label: "Open", action: onOpen },
    { label: channel.enabled ? "Switch off" : "Switch on", action: onSwitch },
    ...(onEdit ? [{ label: "Change", action: onEdit }] : []),
    { label: "Remove channel", action: onRemove, danger: true },
  ]);
  const Icon = iconOf(channel.kind);
  const state = stateOf(channel, all.running);
  return (
    <li className="list-none" {...menu.bind}>
      <button type="button" onClick={onOpen} aria-current={selected ? "true" : undefined}
        className={cn("flex w-full min-w-0 items-center gap-3 rounded-[14px] px-2.5 py-2 text-left outline-none focus-visible:ring-2 focus-visible:ring-inset focus-visible:ring-accent",
          selected ? "bg-accent-soft" : "hover:bg-shell-surface-hover")}>
        <span aria-hidden="true" className="flex size-9 shrink-0 items-center justify-center rounded-full bg-shell-surface-active"><Icon size={17} /></span>
        <span className="flex min-w-0 flex-1 flex-col">
          <span className="truncate text-sm font-semibold">{all.kinds.find((k) => k.id === channel.kind)?.name ?? channel.kind}</span>
          <span className={cn("truncate text-[13px]", TONE[state.tone])}>{state.word}</span>
        </span>
      </button>
      {menu.node}
    </li>
  );
}
