import { useState, useEffect, useCallback } from "react";
import { XCircle, ScrollText } from "lucide-react";
import { isGrantExpired, revokeAgentScopeFromProject, type GrantRow } from "./grants-api";
import { Ask, type Question } from "../Ask";
import { DANGER_TEXT, QUIET_TEXT, WARN_TEXT } from "../look";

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
  const [question, setQuestion] = useState<Question | null>(null);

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

  function askRevoke(scope: string, projectId: string) {
    setQuestion({
      title: `Revoke ${scope}?`,
      message: `${agentLabel} loses this on project ${projectId}.`,
      confirm: "Revoke",
      danger: true,
      run: async () => {
        setRevokingKey(`${projectId}:${scope}`);
        try {
          await revokeAgentScopeFromProject(canonicalId, projectId, scope);
          void load();
          onRevoked();
          return null;
        } catch (e: unknown) {
          return e instanceof Error ? e.message : "Network error";
        } finally {
          setRevokingKey(null);
        }
      },
    });
  }

  return (
    <section className="mt-1 border-t border-shell-border pt-2" aria-label={`Project grants for ${agentLabel}`}>
      <div className={`mb-1.5 flex items-center gap-2 text-xs font-semibold ${QUIET_TEXT}`}>
        <ScrollText size={12} aria-hidden="true" />
        <span>Project grants</span>
      </div>
      {loading && <div className={`py-1 text-[13px] ${QUIET_TEXT}`}>Loading grants…</div>}
      {error && <div className={`text-[13px] ${DANGER_TEXT}`} role="alert">{error}</div>}
      {byProject.size === 0 && !loading && !error && (
        <div className={`py-1 text-[13px] ${QUIET_TEXT}`}>No project-bound grants.</div>
      )}
      {[...byProject.entries()].map(([projectId, scopes]) => (
        <div key={projectId ?? "global"} className="mb-2 last:mb-0">
          <div className={`mb-1 text-xs ${QUIET_TEXT}`}>{projectId ? `Project: ${projectId}` : "Global"}</div>
          <div className="flex flex-wrap gap-1.5">
            {scopes.map((g) => {
              const expired = isGrantExpired(g.expires_at, now);
              const rowTitle = g.expires_at
                ? `Granted ${g.granted_at} \u00b7 expires ${g.expires_at}`
                : `Granted ${g.granted_at}`;
              return (
                <span
                  key={`${projectId ?? "global"}:${g.scope}`}
                  className="inline-flex min-h-8 items-center gap-1.5 rounded-full bg-shell-surface-active pl-3 pr-1 text-xs"
                  title={rowTitle}
                >
                  <code className="font-mono">{g.scope}</code>
                  {expired && (
                    <span className={`font-semibold ${WARN_TEXT}`} title={`This grant expired at ${g.expires_at} and has no effect`}>
                      expired
                    </span>
                  )}
                  {projectId && !expired ? (
                    <button
                      type="button"
                      onClick={() => askRevoke(g.scope, projectId)}
                      disabled={revokingKey === `${projectId}:${g.scope}`}
                      className="grid size-7 place-items-center rounded-full outline-none hover:bg-shell-bg focus-visible:ring-2 focus-visible:ring-accent disabled:opacity-50 max-md:size-11"
                      aria-label={`Revoke ${g.scope} from ${agentLabel}`}
                      title="Revoke this scope"
                    >
                      <XCircle size={14} aria-hidden="true" />
                    </button>
                  ) : (
                    <span className="w-2" />
                  )}
                </span>
              );
            })}
          </div>
        </div>
      ))}
      {question && <Ask question={question} onClose={() => setQuestion(null)} />}
    </section>
  );
}
