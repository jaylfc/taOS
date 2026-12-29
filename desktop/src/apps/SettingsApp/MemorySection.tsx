import { useState, useEffect } from "react";
import { AlertCircle, Save } from "lucide-react";
import { Button, Card, Label, Switch } from "@/components/ui";
import { MemoryStorePanel } from "@/apps/SettingsApp/MemoryStorePanel";

interface MemorySettings {
  capture_conversations?: boolean;
  capture_notes?: boolean;
  capture_files?: boolean;
  capture_searches?: boolean;
  [key: string]: boolean | undefined;
}

const MEMORY_TOGGLES: { key: keyof MemorySettings; label: string; desc: string }[] = [
  { key: "capture_conversations", label: "Conversations", desc: "Messages you send to agents in the Message Hub" },
  { key: "capture_notes", label: "Notes", desc: "Notes from the Text Editor app" },
  { key: "capture_files", label: "File activity", desc: "Files you upload or open" },
  { key: "capture_searches", label: "Search queries", desc: "What you search for in global search" },
];

export function MemorySection() {
  const [settings, setSettings] = useState<MemorySettings | null>(null);
  const [stats, setStats] = useState<{ total: number; collections: Record<string, number> } | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [memoryUrl, setMemoryUrl] = useState("http://localhost:7900");
  const [memoryUrlDirty, setMemoryUrlDirty] = useState(false);
  const [memoryUrlSaving, setMemoryUrlSaving] = useState(false);
  const [memoryUrlError, setMemoryUrlError] = useState<string | null>(null);

  useEffect(() => {
    fetch("/api/user-memory/settings")
      .then((r) => (r.ok ? r.json() : null))
      .then((data) => {
        if (data) setSettings(data);
        else setSettings({});
      })
      .catch(() => {
        setSettings({});
        setError("Could not load memory settings.");
      });

    fetch("/api/user-memory/stats")
      .then((r) => (r.ok ? r.json() : null))
      .then((data) => {
        if (data) setStats(data);
      })
      .catch(() => {});

    fetch("/api/settings/memory-url")
      .then((r) => (r.ok ? r.json() : null))
      .then((data) => {
        if (data?.url) setMemoryUrl(data.url);
      })
      .catch(() => {});
  }, []);

  const update = (key: keyof MemorySettings, value: boolean) => {
    const next: MemorySettings = { ...(settings || {}), [key]: value };
    setSettings(next);
    fetch("/api/user-memory/settings", {
      method: "PUT",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ [key]: value }),
    })
      .then((r) => {
        if (!r.ok) setError(`Failed to save setting (${r.status})`);
        else setError(null);
      })
      .catch(() => setError("Could not reach backend."));
  };

  const saveMemoryUrl = async () => {
    setMemoryUrlSaving(true);
    setMemoryUrlError(null);
    try {
      const res = await fetch("/api/settings/memory-url", {
        method: "PUT",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify({ url: memoryUrl }),
      });
      if (res.ok) {
        setMemoryUrlDirty(false);
      } else {
        const data = await res.json();
        setMemoryUrlError(data.error || `Failed to save (${res.status})`);
      }
    } catch {
      setMemoryUrlError("Could not reach backend.");
    }
    setMemoryUrlSaving(false);
  };

  if (!settings) {
    return (
      <section aria-label="Memory capture settings">
        <h2 className="text-lg font-semibold mb-5">Memory Capture</h2>
        <p className="text-sm text-shell-text-tertiary">Loading...</p>
      </section>
    );
  }

  return (
    <section aria-label="Memory capture settings">
      <h2 className="text-lg font-semibold mb-2">Memory Capture</h2>
      <p className="text-sm text-shell-text-tertiary mb-5">
        Choose what activity gets saved to your personal memory index. All data stays on this device.
      </p>

      {error && (
        <p className="mb-3 text-xs text-amber-400 flex items-center gap-1.5">
          <AlertCircle size={12} /> {error}
        </p>
      )}

      <div className="space-y-2">
        {MEMORY_TOGGLES.map((item) => {
          const checked = !!settings[item.key];
          const id = `capture-${String(item.key)}`;
          return (
            <Card key={String(item.key)} className="p-4 flex items-center justify-between gap-3">
              <div className="flex-1 min-w-0">
                <Label htmlFor={id} className="text-sm font-medium text-shell-text">
                  {item.label}
                </Label>
                <p className="text-xs text-shell-text-tertiary mt-0.5">{item.desc}</p>
              </div>
              <Switch
                id={id}
                checked={checked}
                onCheckedChange={(v) => update(item.key, v)}
                aria-label={`Capture ${item.label}`}
              />
            </Card>
          );
        })}
      </div>

      {/* --- Memory URL (taOSmd) --- */}
      <h3 className="text-sm font-medium mt-6 mb-2">taOSmd Server URL</h3>
      <p className="text-xs text-shell-text-tertiary mb-3">
        URL of the taOSmd memory server. Change this to point to a remote instance.
      </p>
      <div className="flex items-start gap-2">
        <input
          type="text"
          value={memoryUrl}
          onChange={(e) => { setMemoryUrl(e.target.value); setMemoryUrlDirty(true); }}
          className="flex-1 px-3 py-2 text-sm rounded bg-white/5 border border-white/10 text-shell-text focus:outline-none focus:border-sky-500/50"
          placeholder="http://localhost:7900"
          aria-label="taOSmd memory server URL"
        />
        <Button
          size="sm"
          onClick={saveMemoryUrl}
          disabled={!memoryUrlDirty || memoryUrlSaving}
          aria-label="Save memory URL"
        >
          <Save size={14} />
          {memoryUrlSaving ? "Saving..." : "Save"}
        </Button>
      </div>
      {memoryUrlError && (
        <p className="mt-2 text-xs text-amber-400 flex items-center gap-1.5">
          <AlertCircle size={12} /> {memoryUrlError}
        </p>
      )}

      {stats && (
        <Card className="mt-6 p-4">
          <h3 className="text-sm font-medium mb-3">Stored chunks</h3>
          <div className="text-xs text-shell-text-secondary mb-2 tabular-nums">
            Total: {stats.total}
          </div>
          {Object.keys(stats.collections || {}).length > 0 ? (
            <ul className="space-y-1 text-xs text-shell-text-tertiary">
              {Object.entries(stats.collections).map(([name, count]) => (
                <li key={name} className="flex justify-between tabular-nums">
                  <span>{name}</span>
                  <span>{count}</span>
                </li>
              ))}
            </ul>
          ) : (
            <p className="text-xs text-shell-text-tertiary">No memories captured yet.</p>
          )}
        </Card>
      )}

      <MemoryStorePanel />
    </section>
  );
}
