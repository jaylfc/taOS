import { useEffect, useState } from "react";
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
  const saved = String(provider.keep_alive_minutes ?? 10);
  const [keepAlive, setKeepAlive] = useState(saved);
  const [invalid, setInvalid] = useState(false);
  useEffect(() => setKeepAlive(saved), [saved]);

  function saveKeepAlive() {
    const minutes = Number(keepAlive);
    const valid = keepAlive.trim() !== "" && Number.isInteger(minutes) && minutes >= 0 && minutes <= 60;
    setInvalid(!valid);
    if (valid && keepAlive !== saved) void onPatch({ keep_alive_minutes: minutes });
  }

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
              onChange={(e) => setKeepAlive(e.target.value)}
              onBlur={saveKeepAlive}
              aria-label="Keep alive (minutes, 0 = always on)"
              aria-invalid={invalid}
              className="w-16 text-xs bg-white/5 border border-white/10 rounded px-2 py-1 text-right"
            />
          </div>
        )}
        {invalid && provider.auto_manage && editable && (
          <p role="alert" className="text-[11px] text-red-400 text-right">
            Enter a number from 0 to 60.
          </p>
        )}
      </CardContent>
    </Card>
  );
}
