import { useState } from "react";
import { Card, CardContent } from "@/components/ui";
import type { Provider } from "./types";

export function ProviderLifecycleCard({
  provider,
  editable,
  busy,
  onPatch,
}: {
  provider: Provider;
  editable: boolean;
  busy: boolean;
  onPatch: (patch: Record<string, unknown>) => Promise<void>;
}) {
  const [keepAlive, setKeepAlive] = useState(provider.keep_alive_minutes ?? 10);
  return (
    <Card className="p-3">
      <CardContent className="p-0 space-y-2.5">
        <span className="text-[10px] uppercase tracking-wide text-shell-text-tertiary">Lifecycle</span>
        <div className="flex items-center justify-between">
          <span className="text-xs text-shell-text-secondary">Auto manage</span>
          {editable ? (
            <button
              type="button"
              role="switch"
              aria-checked={provider.auto_manage ?? false}
              aria-label="Toggle auto manage"
              disabled={busy}
              onClick={() => void onPatch({ auto_manage: !(provider.auto_manage ?? false) })}
              className={`w-8 h-4 rounded-full transition-colors relative ${
                (provider.auto_manage ?? false) ? "bg-emerald-500" : "bg-zinc-600"
              }`}
            >
              <span
                className={`absolute left-0.5 top-0.5 w-3 h-3 rounded-full bg-white transition-transform ${
                  (provider.auto_manage ?? false) ? "translate-x-4" : "translate-x-0.5"
                }`}
              />
            </button>
          ) : (
            <span className="text-xs text-shell-text-tertiary">
              {provider.auto_manage ? "On" : "Off"}
            </span>
          )}
        </div>
        {provider.auto_manage && editable && (
          <div className="flex items-center justify-between gap-2">
            <span className="text-xs text-shell-text-secondary">Keep alive (minutes, 0 = always on)</span>
            <input
              type="number"
              min={0}
              max={60}
              value={keepAlive}
              onChange={(e) => setKeepAlive(Number(e.target.value))}
              onBlur={(e) => void onPatch({ keep_alive_minutes: Number(e.target.value) })}
              className="w-16 text-xs bg-white/5 border border-white/10 rounded px-2 py-1 text-right"
            />
          </div>
        )}
      </CardContent>
    </Card>
  );
}
