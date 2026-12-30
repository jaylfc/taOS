import { Monitor, Network, type LucideIcon } from "lucide-react";
import { GroupCard, SearchField, useMenu } from "@/components/look";
import { cn } from "@/lib/utils";
import { hostLabel, type SshHost } from "./types";

const RING = "outline-none focus-visible:ring-2 focus-visible:ring-inset focus-visible:ring-accent";

function Choice({ icon: Icon, name, text, onClick }: { icon: LucideIcon; name: string; text: string; onClick: () => void }) {
  return (
    <button type="button" onClick={onClick} aria-label={name}
      className={cn("flex items-center gap-3.5 rounded-[20px] bg-shell-surface p-4 text-left hover:bg-shell-surface-hover", RING)}>
      <span className="flex size-10 shrink-0 items-center justify-center rounded-full bg-shell-surface-active">
        <Icon size={18} aria-hidden="true" />
      </span>
      <span className="min-w-0">
        <span className="block text-sm font-semibold text-shell-text">{name}</span>
        <span className="mt-0.5 block text-[13px] text-shell-text/70">{text}</span>
      </span>
    </button>
  );
}

function RecentRow({ host, onOpen, onRemove }: { host: SshHost; onOpen: () => void; onRemove: () => void }) {
  const menu = useMenu(() => [
    { label: "Connect", action: onOpen },
    { label: "Remove from recent", action: onRemove },
  ]);
  return (
    <div className="-mx-2.5 min-w-0 flex-1" {...menu.bind}>
      <button type="button" aria-label={`Connect to ${hostLabel(host)}`} onClick={onOpen}
        className={cn("flex min-h-11 w-full items-center gap-3 rounded-xl px-2.5 text-left hover:bg-shell-surface-hover", RING)}>
        <Network size={18} className="shrink-0 text-shell-text/70" aria-hidden="true" />
        <span className="min-w-0">
          <span className="block truncate font-mono text-sm text-shell-text">{host.username}@{host.host}</span>
          <span className="block text-[13px] text-shell-text/70">Port {host.port}</span>
        </span>
      </button>
      {menu.node}
    </div>
  );
}

export function TerminalPicker({ recent, query, onQuery, onLocal, onSsh, onRemove }: {
  recent: SshHost[];
  query: string;
  onQuery: (q: string) => void;
  onLocal: () => void;
  onSsh: (host?: SshHost) => void;
  onRemove: (h: SshHost) => void;
}) {
  const shown = recent.filter((h) => hostLabel(h).toLowerCase().includes(query.trim().toLowerCase()));
  return (
    <div className="h-full overflow-y-auto">
      <div className="mx-auto flex w-full max-w-2xl flex-col gap-4 p-4 pb-8">
        <h2 className="m-0 px-1 text-[22px] font-bold leading-7 tracking-tight max-md:text-[30px] max-md:leading-[38px]">Terminal</h2>
        <div className="grid grid-cols-1 gap-2.5 sm:grid-cols-2">
          <Choice icon={Monitor} name="Local shell" text="On the computer that runs taOS" onClick={onLocal} />
          <Choice icon={Network} name="SSH connection" text="On another computer" onClick={() => onSsh()} />
        </div>
        {recent.length > 0 && (
          <>
            <h3 className="m-0 mt-2 px-1 text-[13px] font-semibold text-shell-text/70">Recent SSH connections</h3>
            {(recent.length > 4 || query !== "") && <SearchField value={query} onChange={onQuery} label="Search recent connections" placeholder="Search" />}
            {shown.length === 0
              ? <p className="m-0 px-1 text-sm text-shell-text/70">No recent connection matches.</p>
              : (
                <GroupCard label="Recent SSH connections">
                  {shown.map((h) => <RecentRow key={hostLabel(h)} host={h} onOpen={() => onSsh(h)} onRemove={() => onRemove(h)} />)}
                </GroupCard>
              )}
          </>
        )}
      </div>
    </div>
  );
}
