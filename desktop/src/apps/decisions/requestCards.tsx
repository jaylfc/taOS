import { useEffect, useRef, useState } from "react";
import { Clock, KeyRound, ShieldQuestion } from "lucide-react";
import { Button } from "@/components/ui";
import { ConsentActions } from "@/components/ConsentActions";
import { withCsrf } from "@/lib/csrf";
import { serverErrorText } from "./serverError";

export interface ExistingAgent {
  canonical_id: string;
  handle: string;
  display_name: string;
  origin?: string | null;
  explanation: string;
  actions: string[];
}

// A pending external-agent access request (consent loop). Surfaced here as an
// audit/manager view alongside decisions; the inline Allow/Deny reuses the same
// ConsentActions as the bell + toast. When existing_agent is set, the name is
// already an active agent and Approve would fail, so the card offers add or deny.
export interface AuthRequest {
  id: string;
  identity_claim: string;
  framework: string;
  requested_scopes: string[];
  reason?: string;
  created_ts?: string;
  project_id?: string;
  duration_secs?: number;
  human_duration?: string;
  existing_agent?: ExistingAgent | null;
}

// A pending scope request from an ALREADY-REGISTERED agent asking for more
// scopes on its own identity (GET /api/agents/scope-requests). A different
// collection from AuthRequest: approving adds grants to the existing
// canonical_id and mints nothing.
export interface ScopeRequest {
  id: string;
  canonical_id: string;
  agent_display_name?: string;
  requested_scopes: string[];
  project_id?: string | null;
  reason?: string;
  created_ts?: string;
}

// created_at is stored as an epoch-seconds REAL on the backend, but the API
// may also serialise ISO strings; normalise both to milliseconds.
export function toMillis(ts: number | string): number {
  if (typeof ts === "number") return ts < 1e12 ? ts * 1000 : ts;
  const parsed = Date.parse(ts);
  return Number.isNaN(parsed) ? Date.now() : parsed;
}

export function relativeTime(ts: number | string): string {
  const diff = Date.now() - toMillis(ts);
  const mins = Math.floor(diff / 60_000);
  if (mins < 1) return "just now";
  if (mins < 60) return `${mins}m ago`;
  const hrs = Math.floor(mins / 60);
  if (hrs < 24) return `${hrs}h ago`;
  const days = Math.floor(hrs / 24);
  return `${days}d ago`;
}

function HeldHandleCard({
  req,
  onResolved,
}: {
  req: AuthRequest;
  onResolved: () => void;
}) {
  const held = req.existing_agent!;
  const display = held.display_name || held.handle || req.identity_claim;
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [projectId, setProjectId] = useState("");
  const [projects, setProjects] = useState<{ id: string; name: string }[]>([]);
  const [projectsLoading, setProjectsLoading] = useState(true);
  const [projectsError, setProjectsError] = useState<string | null>(null);
  const [reloadToken, setReloadToken] = useState(0);
  const [renewPromptBinding, setRenewPromptBinding] = useState<string | null>(null);
  const [renewConfirmedBinding, setRenewConfirmedBinding] = useState<string | null>(null);

  // Always load projects, even when the request names one: a requested id must
  // be validated against visible projects before it is adopted (an unknown id
  // must not silently disable the picker), and the project name must be shown
  // with the other grant terms before an operator clicks Add.
  useEffect(() => {
    let alive = true;
    setProjectsLoading(true);
    setProjectsError(null);
    fetch("/api/projects?status=active", { credentials: "include" })
      .then(async (res) => {
        if (!res.ok) {
          const data = await res.json().catch(() => ({}));
          throw new Error(serverErrorText(data, `Could not load projects (${res.status})`));
        }
        return res.json();
      })
      .then((data) => {
        if (!alive) return;
        const items = Array.isArray(data?.items) ? data.items : [];
        setProjects(
          items
            .filter((item: { id?: string }) => typeof item?.id === "string")
            .map((item: { id: string; name?: string }) => ({
              id: item.id,
              name: item.name || item.id,
            })),
        );
      })
      .catch((e) => {
        if (!alive) return;
        setProjects([]);
        setProjectsError(e instanceof Error ? e.message : "Could not load projects");
      })
      .finally(() => {
        if (alive) setProjectsLoading(false);
      });
    return () => {
      alive = false;
    };
  }, [reloadToken]);

  async function post(
    path: string,
    body?: Record<string, unknown>,
    opts?: { renewable?: boolean; binding?: string },
  ) {
    setError(null);
    setBusy(true);
    try {
      const res = await fetch(
        path,
        withCsrf({
          method: "POST",
          headers: body ? { "Content-Type": "application/json" } : {},
          body: body ? JSON.stringify(body) : undefined,
          credentials: "include",
        }),
      );
      if (!res.ok) {
        const data = await res.json().catch(() => ({}));
        throw new Error(serverErrorText(data, `Request failed (${res.status})`));
      }
      onResolved();
    } catch (e) {
      const message = e instanceof Error ? e.message : "Request failed";
      setError(message);
      if (opts?.renewable && opts.binding && /renew/i.test(message) && bindingRef.current === opts.binding) {
        setRenewPromptBinding(opts.binding);
      }
    } finally {
      setBusy(false);
    }
  }

  const requestedResolved = req.project_id
    ? projects.find((project) => project.id === req.project_id)
    : undefined;
  const requestedInvalid = Boolean(req.project_id) && !projectsLoading && !projectsError && !requestedResolved;
  const chosenProject = requestedResolved ? requestedResolved.id : projectId;
  // Renewal consent is bound to the exact (agent, project) pair it was shown
  // for. Changing either selection clears it; a delayed 409 for a previous
  // binding is ignored, so renew can never be sent for a different grant.
  const bindingKey = `${held.canonical_id}\u0000${chosenProject}`;
  const bindingRef = useRef(bindingKey);
  bindingRef.current = bindingKey;
  const showRenewPrompt = renewPromptBinding === bindingKey;
  const renewConfirmed = renewConfirmedBinding === bindingKey;
  useEffect(() => {
    setRenewPromptBinding((prev) => (prev !== null && prev !== bindingKey ? null : prev));
    setRenewConfirmedBinding((prev) => (prev !== null && prev !== bindingKey ? null : prev));
  }, [bindingKey]);
  const canAdd =
    held.actions.includes("add_to_project") &&
    Boolean(chosenProject) &&
    !projectsLoading &&
    !projectsError;
  const canDeny = held.actions.includes("deny");
  const durationText = req.human_duration || "no expiry";

  return (
    <li className="flex flex-col gap-2 rounded-xl border border-shell-border bg-shell-bg-deep p-4">
      <div className="flex flex-wrap items-center gap-2">
        <span className="inline-flex items-center gap-1 rounded-full bg-amber-500/10 px-2 py-0.5 text-xs font-medium text-amber-400">
          <ShieldQuestion size={11} className="shrink-0" />
          Access request
        </span>
        <span className="rounded-full bg-shell-surface px-2 py-0.5 text-xs text-shell-text-secondary">
          {req.framework}
        </span>
      </div>
      <p className="text-sm font-medium text-shell-text break-all">{req.identity_claim}</p>
      {req.reason && (
        <p className="text-xs italic text-shell-text-secondary">"{req.reason}"</p>
      )}
      <p className="text-sm text-shell-text">{held.explanation}</p>
      <div className="flex flex-wrap items-center gap-1.5">
        {req.requested_scopes.map((scope) => (
          <span
            key={scope}
            className="rounded bg-shell-surface px-2 py-0.5 text-[11px] font-mono text-shell-text-secondary"
          >
            {scope}
          </span>
        ))}
        <span className="inline-flex items-center gap-1 text-xs text-shell-text-secondary">
          <Clock size={11} className="shrink-0" />
          {durationText}
        </span>
      </div>
      <div className="flex flex-col gap-1 text-xs text-shell-text-secondary">
        <span className="text-shell-text-tertiary">Project</span>
        {projectsLoading && <span>Loading projects…</span>}
        {projectsError && (
          <div className="flex flex-wrap items-center gap-2">
            <span className="text-red-400" role="alert">{projectsError}</span>
            <Button type="button" variant="outline" onClick={() => setReloadToken((n) => n + 1)}>
              Retry
            </Button>
          </div>
        )}
        {!projectsLoading && !projectsError && requestedResolved && (
          <span className="text-sm text-shell-text">{requestedResolved.name}</span>
        )}
        {!projectsLoading && !projectsError && !requestedResolved && (
          <>
            {requestedInvalid && (
              <span className="text-amber-400" role="alert">
                Requested project {req.project_id} was not found; select another project.
              </span>
            )}
            <select
              aria-label="Project"
              value={projectId}
              onChange={(e) => setProjectId(e.target.value)}
              className="rounded-md border border-shell-border bg-shell-surface px-2 py-1 text-sm text-shell-text"
            >
              <option value="">Select a project</option>
              {projects.map((project) => (
                <option key={project.id} value={project.id}>
                  {project.name}
                </option>
              ))}
            </select>
          </>
        )}
      </div>
      <div className="flex flex-wrap gap-2">
        {held.actions.includes("add_to_project") && (
          <Button
            type="button"
            disabled={busy || !canAdd}
            onClick={() =>
              post(
                `/api/agents/auth-requests/${req.id}/use-existing`,
                {
                  project_id: chosenProject,
                  granted_scopes: req.requested_scopes,
                  canonical_id: held.canonical_id,
                  ...(renewConfirmed ? { renew: true } : {}),
                },
                { renewable: true, binding: bindingKey },
              )
            }
          >
            Add {display} to the project
          </Button>
        )}
        {canDeny && (
          <Button
            type="button"
            variant="outline"
            disabled={busy}
            onClick={() => post(`/api/agents/auth-requests/${req.id}/deny`)}
          >
            Deny
          </Button>
        )}
      </div>
      {showRenewPrompt && (
        <label className="flex items-start gap-2 text-xs text-amber-400">
          <input
            type="checkbox"
            checked={renewConfirmed}
            disabled={busy}
            onChange={(e) => setRenewConfirmedBinding(e.target.checked ? bindingKey : null)}
            aria-label="Renew expired grant"
          />
          <span>
            The existing grant for this project expired. Choose renew to replace
            the expired bound, then press Add again.
          </span>
        </label>
      )}
      {error && (
        <p className="text-xs text-red-400" role="alert">
          {error}
        </p>
      )}
    </li>
  );
}

export function AuthRequestCard({
  req,
  onResolved,
}: {
  req: AuthRequest;
  onResolved: () => void;
}) {
  if (req.existing_agent) {
    return <HeldHandleCard req={req} onResolved={onResolved} />;
  }
  return (
    <li className="flex flex-col gap-2 rounded-xl border border-shell-border bg-shell-bg-deep p-4">
      <div className="flex flex-wrap items-center gap-2">
        <span className="inline-flex items-center gap-1 rounded-full bg-amber-500/10 px-2 py-0.5 text-xs font-medium text-amber-400">
          <ShieldQuestion size={11} className="shrink-0" />
          Access request
        </span>
        <span className="rounded-full bg-shell-surface px-2 py-0.5 text-xs text-shell-text-secondary">
          {req.framework}
        </span>
      </div>
      <p className="text-sm font-medium text-shell-text break-all">{req.identity_claim}</p>
      {req.reason && (
        <p className="text-xs italic text-shell-text-secondary">"{req.reason}"</p>
      )}
      {req.requested_scopes.length > 0 && (
        <div className="flex flex-wrap gap-1.5">
          {req.requested_scopes.map((s) => (
            <span
              key={s}
              className="rounded bg-shell-surface px-2 py-0.5 text-[11px] font-mono text-shell-text-secondary"
            >
              {s}
            </span>
          ))}
        </div>
      )}
      <ConsentActions
        requestId={req.id}
        scopes={req.requested_scopes}
        requestedProjectId={req.project_id}
        humanDuration={req.human_duration}
        onResolved={onResolved}
      />
    </li>
  );
}

export function ScopeRequestCard({
  req,
  onResolved,
}: {
  req: ScopeRequest;
  onResolved: () => void;
}) {
  // Every requested scope starts ticked; unticking narrows the grant. The
  // backend enforces narrow-not-widen, so only a subset can ever be sent.
  const [granted, setGranted] = useState<string[]>(req.requested_scopes);
  function toggle(scope: string) {
    setGranted((cur) =>
      cur.includes(scope)
        ? cur.filter((s) => s !== scope)
        : req.requested_scopes.filter((s) => s === scope || cur.includes(s)),
    );
  }
  const display = req.agent_display_name?.trim();
  return (
    <li className="flex flex-col gap-2 rounded-xl border border-shell-border bg-shell-bg-deep p-4">
      <div className="flex flex-wrap items-center gap-2">
        <span className="inline-flex items-center gap-1 rounded-full bg-amber-500/10 px-2 py-0.5 text-xs font-medium text-amber-400">
          <KeyRound size={11} className="shrink-0" />
          Scope request
        </span>
        {/* The agent-supplied project_id is only what was ASKED for. The
            binding that will actually apply is shown by ConsentActions below:
            a global-capable grant lands OS-wide regardless (#3452). */}
        <span className="rounded-full bg-shell-surface px-2 py-0.5 text-xs text-shell-text-secondary">
          {req.project_id ? (
            <>
              Requested project <code>{req.project_id}</code>
            </>
          ) : (
            "No project requested"
          )}
        </span>
        {req.created_ts && (
          <span className="ml-auto inline-flex items-center gap-1 text-xs text-shell-text-tertiary">
            <Clock size={11} className="shrink-0" />
            {relativeTime(req.created_ts)}
          </span>
        )}
      </div>
      <p className="text-sm font-medium text-shell-text break-all">
        {display && display !== req.canonical_id && <span className="mr-1.5">{display}</span>}
        <code className="text-xs text-shell-text-secondary">{req.canonical_id}</code>
      </p>
      {req.reason && (
        <p className="text-xs italic text-shell-text-secondary">"{req.reason}"</p>
      )}
      <fieldset className="flex flex-wrap gap-2">
        <legend className="sr-only">Scopes to grant</legend>
        {req.requested_scopes.map((s) => (
          <label
            key={s}
            className="inline-flex items-center gap-1 rounded bg-shell-surface px-2 py-0.5 text-[11px] font-mono text-shell-text-secondary"
          >
            <input
              type="checkbox"
              checked={granted.includes(s)}
              onChange={() => toggle(s)}
              aria-label={`Grant ${s}`}
            />
            {s}
          </label>
        ))}
      </fieldset>
      <ConsentActions
        requestId={req.id}
        source="agent_scope_requests"
        canonicalId={req.canonical_id}
        scopes={req.requested_scopes}
        grantedScopes={granted}
        requestedProjectId={req.project_id ?? undefined}
        denyReasonRequired
        showEffectiveBinding
        onResolved={onResolved}
      />
    </li>
  );
}
