import type { Provider } from "./types";

export function EngineList({ engines, onOpen }: { engines: Provider[]; onOpen: (name: string) => void }) {
  if (engines.length === 0) return null;
  return (
    <section aria-label="Engines on your computers" className="space-y-2">
      <h2 className="text-sm font-semibold">Engines on your computers ({engines.length})</h2>
      <div className="grid grid-cols-1 sm:grid-cols-2 gap-2.5">
        {engines.map((p) => (
          <button
            key={p.name}
            type="button"
            onClick={() => onOpen(p.name)}
            className="text-left p-3 rounded-lg border border-white/10 bg-white/[0.02] hover:bg-white/[0.05] transition-colors flex items-center justify-between gap-2"
          >
            <div className="min-w-0">
              <p className="text-xs font-semibold truncate">{p.worker_name || p.name}</p>
              <p className="text-[11px] text-shell-text-tertiary">
                {p.type} · {p.models?.length ?? 0} models
              </p>
            </div>
            <span className="text-[10px] px-1.5 py-0.5 rounded-full bg-white/5 text-shell-text-secondary">
              {p.enabled === false ? "Switched off" : p.status === "ok" || p.status === "online" ? "Answered" : "Not answering"}
            </span>
          </button>
        ))}
      </div>
    </section>
  );

}
