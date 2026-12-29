import { useState, useEffect, useCallback } from "react";
import { XCircle, ScrollText } from "lucide-react";
import { isGrantExpired, revokeAgentScopeFromProject, type GrantRow } from "./grants-api";

export function ProjectGrantsPanel({
  canonicalId,
  agentLabel,
  onRevoked,
}: {
  canonicalId: string;
  agentLabel: string;
  onRevoked: () => void;
}) {
  // Admin-only surface. The data comes from GET /api/agents/registry/grants,
  // which is admin-gated (or a registry feed JWT), and the revoke button posts
  // to the owner-or-admin revoke-agent route. A non-admin project owner has no
  // readable source for these rows, so the parent renders this panel for
  // admins only rather than showing an owner a guaranteed 403.
  const [grants, setGrants] = useState<GrantRow[]>([]);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  // Keyed on "<project>:<scope>": the same scope name can be held on several
  // projects, and a revoke in flight on one must not disable the others.
  const [revokingKey, setRevokingKey] = useState<string | null>(null);

  const load = useCallback(async () => {
    setLoading(true);
    setError(null);
    try {
      const res = await fetch(
        `/api/agents/registry/grants?canonical_id=${encodeURIComponent(canonicalId)}`,
        { credentials: "include" },
      );
      if (!res.ok) {
        setError(`Failed to load grants (${res.status})`);
        setGrants([]);
        return;
      }
      const data = (await res.json()) as { grants?: GrantRow[] };
      setGrants(Array.isArray(data.grants) ? data.grants : []);
    } catch (e: unknown) {
      setError(e instanceof Error ? e.message : "Network error");
    } finally {
      setLoading(false);
    }
  }, [canonicalId]);

  useEffect(() => {
    void load();
  }, [load]);

  // Group grants by project_id. The admin ?canonical_id= feed is deliberately
  // unfiltered (see list_active_grants in routes/agent_registry.py), so expired
  // rows arrive here too and must be marked rather than shown as live.
  const now = Date.now();
  const byProject = new Map<string | null, GrantRow[]>();
  for (const g of grants) {
    const key = g.project_id;
    const arr = byProject.get(key) ?? [];
    arr.push(g);
    byProject.set(key, arr);
  }

  async function handleRevoke(scope: string, projectId: string | null) {
    if (projectId === null) return; // Global grants are revoked via the registry entry revoke button.
    if (!window.confirm(`Revoke \`${scope}\` from ${agentLabel} on this project?`)) return;
    const key = `${projectId}:${scope}`;
    setRevokingKey(key);
    try {
      await revokeAgentScopeFromProject(canonicalId, projectId, scope);
      void load();
      onRevoked();
    } catch (e: unknown) {
      setError(e instanceof Error ? e.message : "Network error");
    } finally {
      setRevokingKey(null);
    }
  }

  return (
    <section
      className="mt-2 pt-2 border-t border-white/5"
      aria-label={`Project grants for ${agentLabel}`}
    >
      <div className="flex items-center gap-2 text-[10px] text-shell-text-tertiary uppercase mb-1.5">
        <ScrollText size={10} />
        <span>Project grants</span>
      </div>
      {loading && (
        <div className="text-[11px] text-shell-text-tertiary py-1">Loading grants…</div>
      )}
      {error && (
        <div className="text-[11px] text-red-400" role="alert">{error}</div>
      )}
      {byProject.size === 0 && !loading && !error && (
        <div className="text-[11px] text-shell-text-tertiary py-1">
          No project-bound grants.
        </div>
      )}
      {[...byProject.entries()].map(([projectId, scopes]) => (
        <div
          key={projectId ?? "global"}
          className="mb-2 last:mb-0"
        >
          <div className="text-[10px] text-shell-text-tertiary mb-1">
            {projectId ? `Project: ${projectId}` : "Global"}
          </div>
          <div className="flex flex-wrap gap-1">
            {scopes.map((g) => {
              const expired = isGrantExpired(g.expires_at, now);
              const rowTitle = g.expires_at
                ? `Granted ${g.granted_at} \u00b7 expires ${g.expires_at}`
                : `Granted ${g.granted_at}`;
              return (
                <span
                  key={`${projectId ?? "global"}:${g.scope}`}
                  className="inline-flex items-center gap-1 px-1.5 py-0.5 rounded text-[10px] bg-white/5 border border-white/10"
                  title={rowTitle}
                >
                  <code className="font-mono">{g.scope}</code>
                  {expired && (
                    <span
                      className="px-1 rounded-sm text-[9px] uppercase tracking-wide bg-amber-500/10 border border-amber-500/30 text-amber-300"
                      title={`This grant expired at ${g.expires_at} and has no effect`}
                    >
                      expired
                    </span>
                  )}
                  {projectId && !expired && (
                    <button
                      type="button"
                      onClick={() => handleRevoke(g.scope, projectId)}
                      disabled={revokingKey === `${projectId}:${g.scope}`}
                      className="hover:text-red-400 disabled:opacity-50"
                      aria-label={`Revoke ${g.scope} from ${agentLabel}`}
                      title="Revoke this scope"
                    >
                      <XCircle size={10} />
                    </button>
                  )}
                </span>
              );
            })}
          </div>
        </div>
      ))}
    </section>
  );
}
