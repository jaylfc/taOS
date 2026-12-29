import { useState } from "react";
import { PillButton, Toggle } from "@/components/look";
import { usePending } from "@/hooks/use-overlap";
import { MemoryStorePanel } from "@/apps/SettingsApp/MemoryStorePanel";
import { Group, Input, Loading, Nothing, Problem, Row, Spot } from "./parts";
import { isObject, send, useRead } from "./use-read";

type MemorySettings = Record<string, boolean | undefined>;

const KINDS = [
  { key: "capture_conversations", label: "Conversations", desc: "Messages you send to agents" },
  { key: "capture_notes", label: "Notes", desc: "Notes from the Text Editor" },
  { key: "capture_files", label: "File activity", desc: "Files you upload or open" },
  { key: "capture_searches", label: "Search queries", desc: "What you look for in the search" },
];

const JSON_PUT = { method: "PUT", headers: { "Content-Type": "application/json" } };

function Capture() {
  const { data, failed, busy, reload, set } = useRead("/api/user-memory/settings", (b) => (isObject(b) ? (b as MemorySettings) : null));
  const saving = usePending();
  const [error, setError] = useState<string | null>(null);

  const update = (key: string, value: boolean) => saving.run(key, async () => {
    setError(null);
    const problem = await send("/api/user-memory/settings", { ...JSON_PUT, body: JSON.stringify({ [key]: value }) });
    if (problem) setError(problem);
    else set((now) => ({ ...now, [key]: value }));
  });

  return (
    <Spot id="memory.capture">
      {failed && <Problem onRetry={reload}>Could not load memory settings.</Problem>}
      {!data && busy && <Loading />}
      {error && <Problem>{error}</Problem>}
      {data && (
        <Group title="What is remembered" lead="Everything stays on this device.">
          {KINDS.map((k) => (
            <Row key={k.key} title={k.label} hint={k.desc} htmlFor={`memory-${k.key}`}>
              <Toggle id={`memory-${k.key}`} label={`Capture ${k.label}`} checked={!!data[k.key]} disabled={saving.has(k.key)}
                onChange={(v) => void update(k.key, v)} />
            </Row>
          ))}
        </Group>
      )}
    </Spot>
  );
}

function MemoryServer() {
  const { data, failed, busy, reload, set } = useRead("/api/settings/memory-url", (b) =>
    isObject(b) ? { url: typeof b.url === "string" ? b.url : "" } : null);
  const [draft, setDraft] = useState<string | null>(null);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const changed = data !== null && draft !== null && draft !== data.url;

  const save = async () => {
    if (!changed) return;
    setSaving(true);
    setError(null);
    const problem = await send("/api/settings/memory-url", { ...JSON_PUT, body: JSON.stringify({ url: draft }) });
    if (problem) setError(problem);
    else {
      set({ url: draft });
      setDraft(null);
    }
    setSaving(false);
  };

  return (
    <Spot id="memory.server">
      {failed && <Problem onRetry={reload}>Could not read the server address.</Problem>}
      {!data && busy && <Loading />}
      {data && (
        <Group title="Memory server" lead="Where taOSmd runs. Change it only to use one on another device.">
          <form className="flex min-w-0 flex-1 flex-wrap items-end gap-2 py-1" onSubmit={(e) => { e.preventDefault(); void save(); }}>
            <div className="min-w-0 flex-[1_1_14rem]">
              <label htmlFor="memory-url" className="mb-1 block text-[13px] font-medium">Server address</label>
              <Input id="memory-url" aria-label="taOSmd memory server URL" value={draft ?? data.url} placeholder="http://localhost:7900"
                onChange={(e) => setDraft(e.target.value)} disabled={saving} />
            </div>
            <PillButton type="submit" accessibleName="Save memory URL" disabled={!changed || saving}>{saving ? "Saving..." : "Save"}</PillButton>
            {error && (
              <p role="alert" className="m-0 w-full text-[13px] text-warning-text">
                {error}{" "}
                <button type="button" onClick={() => { setDraft(null); setError(null); }} className="rounded font-semibold underline outline-none focus-visible:ring-2 focus-visible:ring-accent">
                  Go back to the saved address
                </button>
              </p>
            )}
          </form>
        </Group>
      )}
    </Spot>
  );
}

function Stored() {
  const { data, failed, busy, reload } = useRead("/api/user-memory/stats", (b) =>
    isObject(b) && typeof b.total === "number" ? { total: b.total, collections: isObject(b.collections) ? b.collections : {} } : null);
  const value = "text-sm tabular-nums text-shell-text/70";
  return (
    <Spot id="memory.stored">
      {failed && <Problem onRetry={reload}>Could not read how much is stored.</Problem>}
      {!data && busy && <Loading />}
      {data && (
        <Group title="Stored memories">
          <Row title="Total"><span className={value}>{data.total}</span></Row>
          {Object.entries(data.collections).map(([name, count]) => (
            <Row key={name} title={name.charAt(0).toUpperCase() + name.slice(1)}><span className={value}>{String(count)}</span></Row>
          ))}
          {Object.keys(data.collections).length === 0 && <Nothing>No memories captured yet.</Nothing>}
        </Group>
      )}
    </Spot>
  );
}

export function MemorySection() {
  return (
    <section aria-label="Memory capture settings">
      <Capture />
      <MemoryServer />
      <Stored />
      <MemoryStorePanel />
    </section>
  );
}
