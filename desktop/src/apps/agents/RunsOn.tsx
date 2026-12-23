/**
 * "Runs on" in the deploy wizard: this controller or another machine of the
 * cluster. Only a framework that signs in to its own model can go elsewhere.
 */
import { useEffect, useState } from "react";

export interface DeployTarget {
  id: string; // "" is this controller
  name: string;
  free_mb: number | null;
  total_mb: number | null;
  unavailable?: string | null; // why it cannot take an agent
}

export function useDeployTargets(open: boolean) {
  const [targets, setTargets] = useState<DeployTarget[]>([]);
  const [ownSignIn, setOwnSignIn] = useState<string[]>([]);
  const [failed, setFailed] = useState(false);

  useEffect(() => {
    if (!open) return;
    let live = true;
    setFailed(false);
    (async () => {
      try {
        const res = await fetch("/api/agents/deploy/targets", { headers: { Accept: "application/json" } });
        const data = res.ok ? await res.json() : null;
        if (!live) return;
        if (!Array.isArray(data?.targets)) return setFailed(true);
        setTargets(data.targets);
        setOwnSignIn(data.own_sign_in_frameworks ?? []);
      } catch {
        if (live) setFailed(true);
      }
    })();
    return () => { live = false; };
  }, [open]);

  return { targets, ownSignIn, failed };
}

function freeText(t: DeployTarget): string {
  return t.free_mb === null ? "free memory unknown" : `${(t.free_mb / 1024).toFixed(1)} GB free`;
}

export function RunsOn({ targets, failed, canRunElsewhere, value, onChange }: {
  targets: DeployTarget[];
  failed: boolean;
  canRunElsewhere: boolean;
  value: string;
  onChange: (id: string) => void;
}) {
  return (
    <div className="pt-2">
      <label htmlFor="agent-runs-on" className="mb-1.5 block text-xs text-shell-text-secondary">Runs on</label>
      <select
        id="agent-runs-on"
        value={value}
        onChange={(e) => onChange(e.target.value)}
        className="w-full min-h-9 px-3 rounded-lg border border-white/10 bg-shell-bg-deep text-sm text-shell-text"
      >
        {targets.length === 0 && <option value="">This controller</option>}
        {targets.map((t) => (
          <option key={t.id} value={t.id} disabled={!!t.unavailable || (t.id !== "" && !canRunElsewhere)}>
            {t.name} ({t.unavailable ?? freeText(t)})
          </option>
        ))}
      </select>
      {failed && (
        <p role="alert" className="mt-1 text-xs text-amber-300">
          The list of machines could not be loaded.
        </p>
      )}
      {!canRunElsewhere && targets.length > 1 && (
        <p className="mt-1 text-xs text-shell-text-tertiary">
          Other machines are for frameworks that sign in to their own model.
        </p>
      )}
    </div>
  );
}
