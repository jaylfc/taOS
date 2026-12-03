import { useCallback, useEffect, useRef, useState } from "react";
import { AlertCircle, CheckCircle2, KeyRound } from "lucide-react";
import { Card } from "@/components/ui";
import { useIsMobile } from "@/hooks/use-is-mobile";

export interface AgentTokenRow {
  canonical_id: string;
  display_name: string;
  token_expires_at: number | null;
  token_seconds_left: number | null;
  token_state: "ok" | "lapsing" | "lapsed" | "unknown";
  token_issued_by: string | null;
  token_last_error: string | null;
}

interface TokenHealth {
  lapsing_within_days: number;
  agents: AgentTokenRow[];
  lapsing: AgentTokenRow[];
}

/** Plain words for how long is left on a token. Unknown is never shown as fine. */
export function describeTokenLeft(row: AgentTokenRow): string {
  if (row.token_state === "unknown" || row.token_seconds_left == null) {
    return "Not known yet. taOS checks again within a day.";
  }
  const s = row.token_seconds_left;
  if (s <= 0) return "Lapsed. taOS is renewing it.";
  const days = Math.floor(s / 86400);
  if (days >= 1) return `${days} day${days === 1 ? "" : "s"} left`;
  const hours = Math.max(1, Math.floor(s / 3600));
  return `${hours} hour${hours === 1 ? "" : "s"} left`;
}

/** Settings -> Agents. GET /api/agents/registry/token-health lists the agents whose
 *  access token lapses within 7 days (or whose expiry taOS cannot see). Agents renew
 *  their own tokens and taOS re-issues daily, so a name here means that renewal is
 *  not getting through. Cards on a phone, a table on a wide window; same content. */
export function AgentTokensPanel() {
  const [data, setData] = useState<TokenHealth | null>(null);
  const [error, setError] = useState<string | null>(null);
  const isMobile = useIsMobile();
  const mounted = useRef(true);
  useEffect(() => () => { mounted.current = false; }, []);

  const load = useCallback(async () => {
    try {
      const res = await fetch("/api/agents/registry/token-health", { credentials: "include" });
      const body = await res.json().catch(() => null);
      if (!mounted.current) return;
      if (!res.ok || !body || !Array.isArray(body.agents)) {
        setError("Could not load agent access status.");
        return;
      }
      setError(null);
      setData(body as TokenHealth);
    } catch {
      if (mounted.current) setError("Could not reach taOS.");
    }
  }, []);
  useEffect(() => { void load(); }, [load]);

  const days = data?.lapsing_within_days ?? 7;
  const lapsing = data?.lapsing ?? [];

  return (
    <section aria-label="Agent access" className="flex flex-col gap-3">
      <div>
        <h3 className="text-sm font-medium flex items-center gap-1.5"><KeyRound size={14} /> Agent access</h3>
        <p className="text-xs text-shell-text-secondary mt-1">
          Each agent signs in to taOS with a token that lasts 30 days. Agents renew it themselves and taOS
          renews it daily. Agents whose token lapses within {days} days are listed here.
        </p>
      </div>
      {error && (
        <p role="alert" className="text-xs text-amber-400 flex items-center gap-1.5">
          <AlertCircle size={12} /> {error}
        </p>
      )}
      {!data && !error && <p className="text-xs text-shell-text-tertiary">Loading...</p>}
      {data && lapsing.length === 0 && (
        <Card className="p-4">
          <p className="text-xs text-shell-text-secondary flex items-center gap-1.5">
            <CheckCircle2 size={14} /> No agent token lapses within {days} days.
          </p>
        </Card>
      )}
      {data && lapsing.length > 0 && (isMobile ? (
        <ul className="flex flex-col gap-2" aria-label="Agents with tokens lapsing soon">
          {lapsing.map((r) => (
            <li key={r.canonical_id}>
              <Card className="p-3 flex flex-col gap-1">
                <span className="text-sm font-medium break-words">{r.display_name || r.canonical_id}</span>
                <span className={`text-xs ${r.token_state === "ok" ? "" : "text-amber-400"}`}>{describeTokenLeft(r)}</span>
                {r.token_last_error && (
                  <span className="text-xs text-shell-text-tertiary break-words">Last problem: {r.token_last_error}</span>
                )}
              </Card>
            </li>
          ))}
        </ul>
      ) : (
        <Card className="p-0 overflow-x-auto">
          <table className="w-full text-xs">
            <thead>
              <tr className="text-left text-shell-text-tertiary">
                <th scope="col" className="px-3 py-2 font-medium">Agent</th>
                <th scope="col" className="px-3 py-2 font-medium">Token</th>
                <th scope="col" className="px-3 py-2 font-medium">Last problem</th>
              </tr>
            </thead>
            <tbody>
              {lapsing.map((r) => (
                <tr key={r.canonical_id} className="border-t border-white/5">
                  <td className="px-3 py-2">{r.display_name || r.canonical_id}</td>
                  <td className="px-3 py-2 text-amber-400">{describeTokenLeft(r)}</td>
                  <td className="px-3 py-2 text-shell-text-tertiary">{r.token_last_error || "None"}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </Card>
      ))}
    </section>
  );
}
