import { useEffect, useRef, useState } from "react";
import { Dialog, PillButton } from "@/components/look";
import { Input, Label } from "@/components/ui";

export type Person = { name: string; kind: "agent" | "guest" };

export function NewMessageDialog({
  isAdmin,
  onClose,
  onOpenDm,
  onCreateChannel,
}: {
  /** Only an administrator can write to an outside agent first, or make a channel. */
  isAdmin: boolean;
  onClose: () => void;
  onOpenDm: (person: Person) => Promise<boolean>;
  onCreateChannel: (name: string, type: "topic" | "group", topic: string) => Promise<void>;
}) {
  const [query, setQuery] = useState("");
  const [people, setPeople] = useState<Person[]>([]);
  const [loaded, setLoaded] = useState(false);
  const [loadError, setLoadError] = useState<string | null>(null);
  const [name, setName] = useState("");
  const [type, setType] = useState<"topic" | "group">("topic");
  const [topic, setTopic] = useState("");
  // the ref stops a second press before the screen has changed: each request would make a chat
  const pending = useRef(false);
  const [opening, setOpening] = useState(false);

  const once = async (run: () => Promise<void>) => {
    if (pending.current) return;
    pending.current = true;
    setOpening(true);
    try {
      await run();
    } finally {
      pending.current = false;
      setOpening(false);
    }
  };
  const choose = (person: Person) => once(async () => { if (await onOpenDm(person)) onClose(); });

  useEffect(() => {
    let cancelled = false;
    setLoadError(null);
    fetch("/api/agents?include_guests=1")
      .then(async (r) => {
        if (!r.ok) {
          const err = await r.json().catch(() => ({}));
          throw new Error((err as { error?: string }).error || `Could not load people (${r.status})`);
        }
        return r.json();
      })
      .then((rows) => {
        if (cancelled || !Array.isArray(rows)) return;
        setPeople(rows.filter((a: any) => a && typeof a.name === "string").map((a: any) => ({
          name: String(a.name), kind: a.guest ? "guest" : "agent" as const,
        })));
        setLoaded(true);
      })
      .catch((e) => { if (!cancelled) { setLoadError(e instanceof Error ? e.message : "Could not load people."); setLoaded(true); } });
    return () => { cancelled = true; };
  }, []);

  const q = query.trim().toLowerCase();
  const filtered = people.filter((p) => (isAdmin || p.kind === "agent") && p.name.toLowerCase().includes(q));
  const noMatch = loaded && !loadError && filtered.length === 0;

  const body = (
    <div className="space-y-3">
      <div className="space-y-1">
        <Label htmlFor="new-chat-search" className="block uppercase tracking-wider">Person or agent</Label>
        <Input id="new-chat-search" value={query} onChange={(e) => setQuery(e.target.value)} placeholder="Search" aria-label="Search people and agents" />
      </div>
      {!loaded && <div className="text-sm text-shell-text-tertiary" aria-live="polite">Loading people...</div>}
      {loadError && <div role="alert" className="text-xs text-shell-danger">{loadError}</div>}
      <div className="max-h-48 overflow-y-auto border border-shell-border rounded-lg divide-y divide-shell-border">
        {filtered.map((p) => (
          <button key={`${p.kind}-${p.name}`} type="button" className="w-full text-left px-3 py-2 min-h-[44px] hover:bg-shell-surface-hover disabled:opacity-60" disabled={opening} onClick={() => { void choose(p); }}>
            <span className="text-sm text-shell-text">{p.name}</span>
            <span className="ml-2 text-[11px] text-shell-text-tertiary">{p.kind === "guest" ? "Outside agent" : "Agent"}</span>
          </button>
        ))}
        {noMatch && <div className="px-3 py-2 text-sm text-shell-text-tertiary">No matching people or agents.</div>}
      </div>
      {isAdmin && <div className="border-t border-shell-border pt-3 space-y-3">
        <div className="text-xs font-semibold uppercase tracking-wider text-shell-text-tertiary">New channel</div>
        <div className="space-y-1">
          <Label htmlFor="new-channel-name" className="block uppercase tracking-wider">Name</Label>
          <Input id="new-channel-name" value={name} onChange={(e) => setName(e.target.value)} placeholder="general" aria-label="Channel name" />
        </div>
        <div className="space-y-1">
          <Label htmlFor="new-channel-type" className="block uppercase tracking-wider">Type</Label>
          <select id="new-channel-type" value={type} onChange={(e) => setType(e.target.value as "topic" | "group")} className="w-full bg-shell-subtle border border-shell-border rounded-lg px-3 py-2 text-sm text-shell-text outline-none focus:border-accent-line min-h-[44px]" aria-label="Channel type">
            <option value="topic">Topic</option>
            <option value="group">Group</option>
          </select>
        </div>
        <div className="space-y-1">
          <Label htmlFor="new-channel-topic" className="block uppercase tracking-wider">Topic</Label>
          <Input id="new-channel-topic" value={topic} onChange={(e) => setTopic(e.target.value)} placeholder="What is this channel about?" aria-label="Channel topic" />
        </div>
        <PillButton variant="primary" onClick={() => { void once(async () => { await onCreateChannel(name.trim(), type, topic.trim()); }); }} disabled={!name.trim() || opening}>Create channel</PillButton>
      </div>}
    </div>
  );

  return <Dialog title="New message" onClose={onClose} busy={opening}>{body}</Dialog>;
}
