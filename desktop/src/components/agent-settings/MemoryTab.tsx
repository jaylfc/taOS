import { useEffect, useState } from "react";
import { PillButton, Toggle } from "@/components/look";
import { FIELD, HEADING } from "@/apps/agents/look";

interface MemoryTabProps {
  agent: { name: string; memory_plugin?: string };
  onUpdated: () => void;
}

interface LibrarianConfig {
  enabled?: boolean;
  tasks?: Record<string, boolean>;
  fanout?: { default?: string; auto_scale?: boolean };
}

interface MemoryStats {
  notes?: number;
  edges?: number;
  lastWrite?: string;
}

export function MemoryTab({ agent, onUpdated }: MemoryTabProps) {
  const [plugin, setPlugin] = useState<string>(agent.memory_plugin || "taosmd");
  const [librarian, setLibrarian] = useState<LibrarianConfig | null>(null);
  const [stats, setStats] = useState<MemoryStats | null>(null);
  const [advanced, setAdvanced] = useState(false);

  useEffect(() => {
    fetch(`/api/agents/${agent.name}/librarian`)
      .then((r) => (r.ok ? r.json() : null))
      .then(setLibrarian)
      .catch(() => setLibrarian(null));

    fetch(`/api/memory/stats?agent=${agent.name}`)
      .then((r) => (r.ok ? r.json() : null))
      .then((d) =>
        setStats(
          d ? { notes: d.notes, edges: d.edges, lastWrite: d.last_write } : null
        )
      )
      .catch(() => setStats(null));
  }, [agent.name]);

  const changePlugin = async (p: string) => {
    setPlugin(p);
    const body: Record<string, unknown> = { memory_plugin: p };
    if (p === "none") {
      body.memory_mode = "framework";
    }
    await fetch(`/api/agents/${agent.name}/memory`, {
      method: "PATCH",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body),
    });
    onUpdated();
  };

  const patchLib = async (patch: Record<string, unknown>) => {
    const res = await fetch(`/api/agents/${agent.name}/librarian`, {
      method: "PATCH",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(patch),
    });
    if (res.ok) setLibrarian(await res.json());
  };

  return (
    <div className="flex flex-col gap-4 p-4 h-full overflow-auto">
      {/* Plugin selector */}
      <section className="shrink-0">
        <h3 className={`${HEADING} mb-2`}>Memory plugin</h3>
        <div className="flex flex-wrap items-center gap-3">
          <select
            value={plugin}
            onChange={(e) => changePlugin(e.target.value)}
            className={`${FIELD} !w-56`}
            aria-label="Memory plugin"
          >
            <option value="taosmd">taOSmd (built-in)</option>
            <option value="none">None</option>
          </select>
          <a
            href="#store?category=memory"
            className="inline-flex min-h-9 items-center rounded-full px-2 text-sm font-semibold text-accent-strong outline-none focus-visible:ring-2 focus-visible:ring-accent max-md:min-h-11"
          >
            Get more plugins →
          </a>
        </div>
        {plugin === "taosmd" && (
          <p className="mt-2 text-sm text-shell-text/70">
            Persistent memory: knowledge graph, archive, crystal store. Usage
            contract injected at top of every conversation.
          </p>
        )}
      </section>

      {/* Stats strip */}
      {plugin === "taosmd" && (
        <section className="grid grid-cols-3 gap-2">
          {(
            [
              { label: "Notes", value: stats?.notes ?? "—" },
              { label: "Graph edges", value: stats?.edges ?? "—" },
              { label: "Last write", value: stats?.lastWrite ?? "—" },
            ] as Array<{ label: string; value: string | number }>
          ).map((s) => (
            <div key={s.label} className="rounded-[14px] bg-shell-surface p-3">
              <div className="text-lg font-semibold">{s.value}</div>
              <div className="text-xs text-shell-text/70">{s.label}</div>
            </div>
          ))}
        </section>
      )}

      {/* Librarian controls */}
      {plugin === "taosmd" && librarian && (
        <section className="border-t border-shell-border pt-4 flex flex-col gap-3">
          <h3 className={HEADING}>Librarian</h3>

          <label className="flex items-center justify-between text-sm min-h-11">
            <span>Enable Librarian</span>
            <Toggle label="Enable Librarian" checked={!!librarian.enabled} onChange={(on) => patchLib({ enabled: on })} />
          </label>

          <PillButton className="self-start" aria-expanded={advanced} onClick={() => setAdvanced((a) => !a)}>
            {advanced ? "Hide advanced" : "Show advanced…"}
          </PillButton>

          {advanced && (
            <div className="flex flex-col gap-2 pl-4 border-l border-shell-border">
              {Object.entries(librarian.tasks || {}).map(([task, enabled]) => (
                <label
                  key={task}
                  className="flex min-h-11 items-center justify-between gap-3 text-sm"
                >
                  <span>{task}</span>
                  <Toggle label={`Task: ${task}`} checked={!!enabled} onChange={(on) => patchLib({ tasks: { [task]: on } })} />
                </label>
              ))}

              <label className="flex min-h-11 items-center justify-between gap-3 text-sm">
                <span>Fanout</span>
                <select
                  value={librarian.fanout?.default || "low"}
                  onChange={(e) => patchLib({ fanout: e.target.value })}
                  className={`${FIELD} !w-32`}
                  aria-label="Librarian fanout level"
                >
                  {["off", "low", "med", "high"].map((l) => (
                    <option key={l} value={l}>
                      {l}
                    </option>
                  ))}
                </select>
              </label>

              <label className="flex min-h-11 items-center justify-between gap-3 text-sm">
                <span>Auto-scale</span>
                <Toggle label="Librarian auto-scale fanout" checked={!!librarian.fanout?.auto_scale} onChange={(on) => patchLib({ fanout_auto_scale: on })} />
              </label>
            </div>
          )}
        </section>
      )}
    </div>
  );
}
